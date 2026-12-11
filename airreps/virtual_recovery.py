"""Privileged abstract boot and restoration experiment for virtual devices.

No actual reset packet, flash addresses, loader, serial adapter or device
restore mechanism. The independent restoration primitive is an explicit
model assumption: direct assignment to isolated Python memory. Never use
its result as authorization or evidence of recoverability on hardware.
"""
import hashlib
from airreps.airreps_fota import require
from airreps.workspace_status import LENGTH

SIDES=('left','right')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_baseline(original,hashes):
    require(type(original) is dict and type(hashes) is dict and
            set(original)==set(hashes)==set(SIDES),'Both synthetic original images required')
    require(all(type(original[s]) is bytes and 0<len(original[s])<=LENGTH
                and sha(original[s])==hashes[s] for s in SIDES),'Synthetic original image hash mismatch')


def trial(original,hashes,staged,targets,committed,*,fault_side=None):
    validate_baseline(original,hashes)
    require(set(staged)==set(targets)==set(SIDES) and set(committed)<=set(SIDES)
            and fault_side in (None,*SIDES),'Invalid virtual boot context')
    require(all(type(staged[s]) is bytes and type(targets[s]) is bytes and
                0<len(targets[s])<=LENGTH and len(staged[s])==len(targets[s]) for s in SIDES),
            'Invalid virtual staged images')
    require(all(staged[s]==targets[s] for s in committed),'Committed virtual image mismatch')
    # Deliberate hypothetical boot rule; not a device reset or vendor rule.
    installed={s:bytearray(staged[s] if s in committed else original[s]) for s in SIDES}
    before={s:sha(installed[s]) for s in SIDES}
    boot_class=('mixed_virtual_images' if len(committed)==1 else
                'both_virtual_candidates' if len(committed)==2 else 'both_virtual_originals')
    restored=[]
    pending=None
    for s in SIDES:
        if s==fault_side:
            # Test interruption of the assumed primitive; a partial result
            # is never counted as verified even when bytes happen to match.
            pending=s
            break
        installed[s][:]=original[s]
        require(sha(installed[s])==hashes[s] and bytes(installed[s])==original[s],
                'Virtual restoration readback mismatch')
        restored.append(s)
    after={s:sha(installed[s]) for s in SIDES}
    complete=pending is None and restored==list(SIDES) and after==hashes
    return dict(scope='privileged_abstract_virtual_boot_and_restore',
                hypothetical_boot_rule='committed_side_uses_staged_image',
                boot_classification=boot_class,pre_restore_installed_sha256=before,
                post_restore_installed_sha256=after,
                original_sha256=dict(hashes),verified_restored_sides=restored,
                interrupted_restore_side=pending,virtual_original_bytes_restored=complete,
                independent_restore_primitive_assumed=True,
                real_boot_rule_verified=False,real_reset_executed=False,
                hardware_recovery_verified=False,actual_device_verified=False,
                automatic_retries=0,resume_allowed=False,flash_allowed=False)


def exercise(run):
    from airreps.workspace_status import SECTOR
    from airreps.fota_codec import PAGE
    packages={'left':b'L'*PAGE,'right':b'R'*PAGE}
    hashes={s:sha(v) for s,v in packages.items()}
    originals={'left':b'a'*PAGE,'right':b'b'*PAGE}
    original_hashes={s:sha(v) for s,v in originals.items()}
    snapshots={s:bytes(SECTOR) for s in SIDES}
    count=complete=interrupted=0
    for agent in SIDES:
        for at,fault in ((None,None),(17,'lost_before_apply'),(17,'lost_after_apply'),
                         (18,'lost_before_apply'),(18,'lost_after_apply')):
            for restore_fault in (None,*SIDES):
                r=run(packages,hashes,snapshots,agent,commit=True,fault_at=at,fault=fault,
                      original_images=originals,original_hashes=original_hashes,
                      recovery_fault_side=restore_fault)['privileged_virtual_recovery_trial']
                require(r['virtual_original_bytes_restored']==(restore_fault is None)
                        and not r['hardware_recovery_verified'],'Unexpected virtual restore result')
                complete+=r['virtual_original_bytes_restored']
                interrupted+=not r['virtual_original_bytes_restored']
                count+=1
    return dict(cases=count,virtual_restores_complete=complete,virtual_restores_interrupted=interrupted,
                independent_restore_primitive_assumed=True,hardware_recovery_verified=False,flash_allowed=False)
