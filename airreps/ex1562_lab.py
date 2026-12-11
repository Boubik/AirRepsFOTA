"""Integrated offline Ex1562 transfer laboratory.

The nominal queue comes from pinned BullSuper observations. The memory and
page-confirmation model is the existing LEGACY simulator, not a BullSuper
wire implementation. No real responses, calls, activation, or recovery.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps import bullsuper_factory as factory, bullsuper_settings as settings
from airreps import bullsuper_queue as queues, bullsuper_skip as skip
from airreps import bullsuper_states as states
from airreps.firmware_check import check
from airreps.firmware_diff import load_original
from airreps.fota_codec import padded_package
from airreps.workspace_compare import compare, synthetic_snapshots
from airreps.erase_model import prepare
from airreps.fota_replay import replay

SIDES=('left','right')
SCENARIOS=('unknown','erased','matching_prefix','identical','dirty')
BLOCKERS=('actual_s505_manager_and_upgrade_path_unverified',
          'modern_race_program_and_integrity_profiles_unverified',
          'live_partial_skip_and_workspace_freshness_unverified',
          'physical_power_and_filesystem_requirement_unverified',
          'activation_and_post_reset_version_unverified','recovery_unverified')


def merged_pins():
    result={}
    for group in (factory.PINS,settings.PINS,queues.PINS,skip.PINS):
        for sig,digest in group.items():
            require(sig not in result or result[sig]==digest,'Conflicting research method pins')
            result[sig]=digest
    return result


def model(packages,hashes,agent,*,scenarios=None,background=False,
          needs_filesystem=False,interrupt_at=None,program_fault_side=None):
    """Run one nominal transfer against synthetic bytes only.

    Ordinary control stages are placeholders, never synthetic device ACKs.
    No SDK skip label is used to omit a queue object. Full padded readback
    is required even when no pages need programming. No commit/reset phase
    is entered. Hypothetical paired state is evaluated only after both
    sides pass synthetic data checks.
    """
    require(set(packages)==set(hashes)==set(SIDES),'Both physical packages required')
    require(agent in SIDES and type(needs_filesystem) is bool and type(background) is bool,
            'Invalid hypothetical context')
    scenarios=dict.fromkeys(SIDES,'erased') if scenarios is None else scenarios
    require(isinstance(scenarios,dict) and set(scenarios)==set(SIDES) and
            all(x in SCENARIOS for x in scenarios.values()),'Invalid synthetic scenarios')
    require(program_fault_side is None or program_fault_side in SIDES,'Invalid injected fault side')
    rows=queues.queue('transfer',agent,background=background)
    require(interrupt_at is None or type(interrupt_at) is int and 1<=interrupt_at<=len(rows),
            'Invalid interruption index')
    require(interrupt_at is None or program_fault_side is None,'Choose one injected failure')
    snapshots={}
    for side in SIDES:
        padded_package(packages[side])
        require(hashlib.sha256(packages[side]).hexdigest()==hashes[side],'Package digest mismatch')
        snapshots[side]=synthetic_snapshots(packages[side])[scenarios[side]]
    comparisons={}
    prepared={}
    erasures={}
    transfers={}
    verified=set()
    marked=set()
    completed=[]
    failure=None
    for row in rows:
        side,stage=row['side'],row['stage']
        if row['index']==interrupt_at:
            failure=dict(index=row['index'],side=side,stage=stage,reason='synthetic_stage_interruption')
            break
        kind='unexecuted_control_placeholder'
        if stage=='compare_partition':
            c=compare(packages[side],snapshots[side])
            comparisons[side]=c
            if not c['model_resolved']:
                failure=dict(index=row['index'],side=side,stage=stage,reason='unknown_synthetic_workspace')
                break
            kind='synthetic_workspace_comparison'
        elif stage=='erase':
            require(side in comparisons,'Comparison must precede preparation')
            memory,e=prepare(packages[side],snapshots[side])
            erasures[side]=e
            require(memory is not None and e['preparation_complete'] and
                    e['confirmed_erase_sectors']==comparisons[side]['modeled_erase_sectors'],
                    'Synthetic preparation mismatch')
            prepared[side]=memory
            kind='synthetic_sector_preparation'
        elif stage=='program':
            require(side in prepared,'Preparation must precede replay')
            p=replay(packages[side],partner=row['role']=='partner',
                     fault='wrong_readback' if side==program_fault_side else None,
                     prepared_workspace=prepared[side])
            transfers[side]=p
            if not p['replay_complete'] or not p['simulated_readback_verified']:
                failure=dict(index=row['index'],side=side,stage=stage,reason='synthetic_readback_failed')
                break
            require(p['confirmed_pages']==p['expected_pages']==p['requests_attempted']==
                    comparisons[side]['modeled_program_pages'] and
                    p['reconstructed_package_sha256']==hashes[side] and p['automatic_retries']==0,
                    'Synthetic programming evidence mismatch')
            kind='legacy_page_replay_only'
        elif stage=='check_integrity':
            require(side in transfers and transfers[side]['simulated_readback_verified'] and
                    transfers[side]['reconstructed_package_sha256']==hashes[side],
                    'Synthetic integrity missing')
            verified.add(side)
            kind='synthetic_readback_digest_check'
        elif stage=='write_state':
            require(side in verified,'Cannot model mark before synthetic integrity')
            marked.add(side)
            kind='synthetic_marker_only'
        elif stage=='query_state':
            require(verified==marked==set(SIDES),'Both sides must pass synthetic checks')
            kind='unexecuted_state_query_placeholder'
        completed.append(dict(row,evidence_kind=kind))
    complete=failure is None and len(completed)==len(rows) and verified==marked==set(SIDES)
    handler=states.evaluate(states.TRANSFER,states.TRANSFER,manager='ex',
                            needs_filesystem=needs_filesystem) if complete else None
    # SDK callbacks are observations. Even a 100% transfer callback does not
    # establish readiness to apply. Filesystem handling remains a separate gap.
    return dict(scope='offline_ex1562_nominal_transfer_with_legacy_memory_replay',
                agent=agent,background=background,synthetic_scenarios=scenarios,
                package_sha256=dict(hashes),nominal_stage_count=len(rows),
                modeled_prefix=completed,failed_stage=failure,
                synthetic_transfer_complete=complete,synthetic_integrity_sides=sorted(verified),
                synthetic_marker_sides=sorted(marked),comparisons=comparisons,
                erase_models=erasures,page_models=transfers,
                hypothetical_post_transfer_handler=handler,
                hypothetical_needs_filesystem=needs_filesystem,
                filesystem_transfer_modeled=False,modern_wire_protocol_verified=False,
                control_stages_executed=False,actual_device_state_verified=False,
                sdk_partial_skip_applied=False,commit_or_reset_executed=False,
                automatic_retries=0,resume_verified=False,activation_verified=False,
                recovery_verified=False,flash_allowed=False,blockers=list(BLOCKERS))


def exercise():
    packages={'left':b'A'*4096+b'B'*512,'right':b'C'*4096+b'D'*512}
    hashes={s:hashlib.sha256(b).hexdigest() for s,b in packages.items()}
    successful=failed=0
    cases=0
    for agent in SIDES:
        for background in (False,True):
            for a in SCENARIOS:
                for b in SCENARIOS:
                    r=model(packages,hashes,agent,background=background,
                            scenarios={'left':a,'right':b})
                    require(r['synthetic_transfer_complete']==('unknown' not in (a,b)),
                            'Unexpected synthetic snapshot outcome')
                    successful+=r['synthetic_transfer_complete']
                    failed+=not r['synthetic_transfer_complete']
                    cases+=1
            for i in range(1,len(queues.queue('transfer',agent,background=background))+1):
                r=model(packages,hashes,agent,background=background,interrupt_at=i)
                require(not r['synthetic_transfer_complete'] and r['failed_stage']['index']==i
                        and len(r['modeled_prefix'])==i-1,'Unexpected synthetic interruption outcome')
                failed+=1
                cases+=1
            for side in SIDES:
                r=model(packages,hashes,agent,background=background,program_fault_side=side)
                require(not r['synthetic_transfer_complete'] and r['failed_stage']['side']==side,
                        'Unexpected synthetic readback outcome')
                failed+=1
                cases+=1
    return dict(cases=cases,synthetic_transfer_complete=successful,stopped=failed,
                flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test',action='store_true',help='Run synthetic matrix without any input files')
    for name in ('apk','archive','left','right'):
        p.add_argument(name,type=Path,nargs='?')
    a=p.parse_args()
    try:
        paths=(a.apk,a.archive,a.left,a.right)
        if a.self_test:
            require(all(x is None for x in paths),'Self-test accepts no files')
            print(json.dumps(exercise(),indent=2))
            return 0
        require(all(x is not None for x in paths),'Provide APK, original archive and both firmware files')
        evidence=factory.source_check(a.apk,pins=merged_pins(),offer_sites=queues.OFFER_SITES)
        checked=check(a.left,a.right)
        require(checked['target']=='V310.6.505.153','Only .153 has the existing target backup coverage')
        load_original(a.archive)
        packages={}
        for side,path in zip(SIDES,(a.left,a.right)):
            with path.open('rb') as f:
                from airreps.workspace_status import LENGTH
                packages[side]=f.read(LENGTH+1)
        hashes=checked['package_sha256']
        runs=[model(packages,hashes,agent) for agent in SIDES]
        require(all(r['synthetic_transfer_complete'] for r in runs),'Nominal synthetic model failed')
        print(json.dumps(dict(source_check=evidence,target=checked['target'],
            package_sha256=hashes,original_archive_integrity_checked=True,
            erased_workspace_assumed_for_nominal_runs=True,
            nominal_runs=runs,synthetic_fault_matrix=exercise(),
            modern_update_verified=False,flash_allowed=False,blockers=list(BLOCKERS)),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
