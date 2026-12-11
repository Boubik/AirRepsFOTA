"""Connect the legacy queue model to the page replay, entirely offline.

Program and integrity consume actual offline data-plane evidence. Selected
control stages use legacy request codecs and synthetic confirmations. No live transaction or recovery API.
"""
from dataclasses import replace
from contextlib import nullcontext
import hashlib

from airreps.airreps_fota import require
from airreps.fota_codec import padded_package
from airreps.fota_replay import replay, FAULTS
from airreps.workspace_compare import compare, synthetic_snapshots
from airreps.erase_model import prepare, FAULTS as ERASE_FAULTS
from airreps.transaction_guard import Transaction
from airreps.transaction_journal import Journal
from airreps.control_codec import PROFILE, FAULTS as CONTROL_FAULTS, replay_control


def run(packages, hashes, agent, *, fault_side=None, fault=None, fault_at=None, control_fault=None, workspace_snapshots=None, erase_fault=None, journal_path=None):
    # Lazy import avoids a module-level dependency cycle.
    from airreps.fota_plan import queue
    require(set(packages)==set(hashes)=={'left','right'}, 'Both physical packages required')
    require(agent in packages, 'Invalid agent')
    require((fault_side is None and fault is None and fault_at is None) or
            (fault_side in packages and fault in FAULTS), 'Invalid fault selection')
    require(control_fault is None or (fault is None and isinstance(control_fault,tuple) and len(control_fault)==3
            and control_fault[0] in packages and control_fault[1] in PROFILE
            and (control_fault[2] in CONTROL_FAULTS or (control_fault[1]=='commit' and control_fault[2]=='battery_low'))),
            'Invalid control fault selection')
    require(erase_fault is None or (fault is None and control_fault is None
            and isinstance(erase_fault,tuple) and len(erase_fault)==3
            and erase_fault[0] in packages and erase_fault[1] in ERASE_FAULTS
            and type(erase_fault[2]) is int and erase_fault[2]>0), 'Invalid erase fault selection')
    require(workspace_snapshots is None or (isinstance(workspace_snapshots,dict)
            and set(workspace_snapshots)==set(packages)), 'Both synthetic workspace snapshots required')
    snapshots={}
    expected_pages={}
    for side,data in packages.items():
        padded=padded_package(data)
        require(hashlib.sha256(data).hexdigest()==hashes[side], 'Physical package digest mismatch')
        snapshots[side]=b'\xff'*len(padded) if workspace_snapshots is None else workspace_snapshots[side]
        require(snapshots[side] is None or (isinstance(snapshots[side],bytes)
                and len(snapshots[side])==len(padded)), 'Invalid synthetic workspace snapshot')
    tx=Transaction(queue(agent),hashes,'integrated-model')
    transfers={}
    controls=[]
    control_error=None
    evidence={}
    comparisons={}
    prepared={}
    erase_replays={}
    failure_stage=None
    error=None
    with (Journal(journal_path,agent,hashes) if journal_path is not None else nullcontext(None)) as journal:
        for _ in tx.steps:
            event=tx.begin()
            if journal is not None:
                journal.begin(event)
            side=event.side
            if event.stage in PROFILE:
                try:
                    r=replay_control(event.stage,partner=event.role=='partner',
                                     fault=control_fault[2] if control_fault is not None and control_fault[:2]==(side,event.stage) else None)
                    controls.append(dict(r,side=side))
                except ValueError as exc:
                    failure_stage=dict(side=side,stage=event.stage)
                    control_error=str(exc)
                    tx.cancel('fota_fail')
                    break
            if event.stage=='compare_partition':
                comparison=compare(packages[side],snapshots[side])
                comparisons[side]=comparison
                if not comparison['model_resolved']:
                    failure_stage=dict(side=side,stage=event.stage)
                    error='Unknown synthetic workspace contents'
                    tx.cancel('fota_fail')
                    break
                expected_pages[side]=comparison['modeled_program_pages']
            elif event.stage=='erase':
                require(side in comparisons and side not in prepared, 'Missing or duplicate workspace preparation')
                injected=erase_fault if erase_fault is not None and erase_fault[0]==side else None
                memory,erasure=prepare(packages[side],snapshots[side],
                                       fault=injected[1] if injected else None,
                                       fault_at=injected[2] if injected else None)
                erase_replays[side]=erasure
                require(erasure['expected_erase_sectors']==comparisons[side]['modeled_erase_sectors'],
                        'Modeled erase count mismatch')
                if not erasure['preparation_complete']:
                    failure_stage=dict(side=side,stage=event.stage)
                    error='Synthetic erase confirmation or readback unavailable'
                    tx.cancel('fota_fail')
                    break
                require(memory is not None and erasure['confirmed_erase_sectors']==erasure['expected_erase_sectors']
                        and hashlib.sha256(memory).hexdigest()==erasure['prepared_sha256'],
                        'Incomplete synthetic erase evidence')
                prepared[side]=memory
            elif event.stage=='program':
                require(side in prepared and side not in transfers, 'Program without modeled preparation or duplicate program')
                r=replay(packages[side],partner=event.role=='partner',
                         fault=fault if side==fault_side else None,
                         fault_at=fault_at if side==fault_side else None,
                         prepared_workspace=prepared[side])
                transfers[side]=r
                if not (r.get('replay_complete') is True and
                        r.get('simulated_readback_verified') is True and
                        r.get('route')==event.role and
                        r.get('confirmed_pages')==r.get('expected_pages')==r.get('requests_attempted')==expected_pages[side] and
                        r.get('automatic_retries')==0 and
                        r.get('reconstructed_package_sha256')==hashes[side]):
                    failure_stage=dict(side=side,stage=event.stage)
                    error=r.get('error') or 'Program replay evidence mismatch'
                    tx.cancel('fota_fail')
                    break
                evidence[side]=r['reconstructed_package_sha256']
            elif event.stage=='check_integrity':
                # Do not manufacture an integrity confirmation from the expected
                # manifest. It must be derived from successful replay/readback.
                event=replace(event,package_sha256=evidence.get(side))
            if not tx.accept(event):
                failure_stage=dict(side=side,stage=event.stage)
                error=tx.report()['terminal_reason']
                break
            if journal is not None:
                journal.confirm(event)
        if journal is not None and tx.failed is not None:
            journal.abort()
    report=tx.report()
    return dict(report,agent=agent,package_sha256=dict(hashes),transfer_replays=transfers,
                synthetic_workspace_comparisons=comparisons,synthetic_erase_replays=erase_replays,
                simulated_readback_sides=sorted(evidence),failure_stage=failure_stage,
                data_plane_error=error,control_plane_error=control_error,control_replays=controls,
                other_stage_confirmations_synthetic=True,
                actual_device_verified=False)


def validate_faults():
    """Small deterministic payloads keep fault-injection tests inexpensive.

    The nominal production-size packages are replayed separately by run().
    """
    packages={'left':b'L'*4097,'right':b'R'*4097}
    hashes={s:hashlib.sha256(data).hexdigest() for s,data in packages.items()}
    cases=0
    for agent in packages:
        for side in packages:
            for fault in FAULTS:
                locations=(None,) if fault=='wrong_readback' else (1,17)
                for at in locations:
                    r=run(packages,hashes,agent,fault_side=side,fault=fault,fault_at=at)
                    require(not r['simulation_complete'] and not r['simulated_commits']
                            and r['failure_stage']=={'side':side,'stage':'program'}
                            and side not in r['simulated_readback_sides']
                            and r['automatic_retries']==0 and not r['flash_allowed'],
                            'Failed data plane advanced transaction')
                    cases+=1
    return dict(cases_checked=cases,synthetic_small_packages=True,
                no_simulated_commit_on_transfer_failure=True,flash_allowed=False)


def validate_control_faults():
    """Exercise every modeled control fault at every side/role boundary.

    These cases use synthetic status-only replies and small distinct packages.
    A confirmed Partner commit may precede an Agent commit failure; it must
    remain visible as a partial outcome, never be reported as a rollback.
    """
    from airreps.fota_plan import queue
    from airreps.transaction_guard import MUTATING_STAGES

    packages={'left':b'L'*4097,'right':b'R'*4097}
    hashes={s:hashlib.sha256(data).hexdigest() for s,data in packages.items()}
    cases=0
    partial_commits=0
    for agent in packages:
        steps=queue(agent)
        for index, step in enumerate(steps):
            stage,side=step['stage'],step['side']
            if stage not in PROFILE:
                continue
            faults=CONTROL_FAULTS+ (('battery_low',) if stage=='commit' else ())
            prefix=steps[:index]
            prior_controls=[(s['side'],s['stage'],s['role']) for s in prefix if s['stage'] in PROFILE]
            prior_commits=[s['side'] for s in prefix if s['stage']=='commit']
            ambiguous=bool(prior_commits) or stage in MUTATING_STAGES
            reconcile=ambiguous or any(s['stage'] in MUTATING_STAGES for s in prefix)
            for fault in faults:
                r=run(packages,hashes,agent,control_fault=(side,stage,fault))
                require(r['simulation_complete'] is False
                        and r['stages_confirmed']==index
                        and r['failure_stage']=={'side':side,'stage':stage}
                        and r['terminal_reason']=='fota_fail'
                        and bool(r['control_plane_error'])
                        and r['data_plane_error'] is None
                        and r['simulated_commits']==prior_commits
                        and [(c['side'],c['stage'],c['route']) for c in r['control_replays']]==prior_controls
                        and r['ambiguous_mutation'] is ambiguous
                        and r['requires_reconciliation'] is reconcile
                        and r['automatic_retries']==0
                        and r['resume_verified'] is False
                        and r['flash_allowed'] is False,
                        'Control fault advanced or misclassified transaction')
                cases+=1
                partial_commits+=bool(prior_commits)
    return dict(cases_checked=cases,partial_commit_cases=partial_commits,
                synthetic_small_packages=True,exact_confirmed_prefix_checked=True,
                no_automatic_retry_or_resume=True,flash_allowed=False)


def validate_erase_faults():
    """Check first/last dirty sector failures on each side and route."""
    packages={'left':b'L'*4097,'right':b'R'*4097}
    hashes={s:hashlib.sha256(data).hexdigest() for s,data in packages.items()}
    snapshots={s:synthetic_snapshots(data)['dirty'] for s,data in packages.items()}
    cases=0
    for agent in packages:
        for side in packages:
            for at in (1,2):
                reference=None
                for fault in ERASE_FAULTS:
                    r=run(packages,hashes,agent,workspace_snapshots=snapshots,
                          erase_fault=(side,fault,at))
                    e=r['synthetic_erase_replays'][side]
                    require(r['simulation_complete'] is False
                            and r['failure_stage']==dict(side=side,stage='erase')
                            and side not in r['transfer_replays']
                            and side not in r['simulated_readback_sides']
                            and not r['simulated_commits']
                            and r['ambiguous_mutation'] is True
                            and r['requires_reconciliation'] is True
                            and e['confirmed_erase_sectors']==at-1
                            and e['attempted_erase_sectors']==at
                            and e['ambiguous_sector_index']==at-1
                            and e['prepared_sha256'] is None
                            and r['automatic_retries']==0 and not r['resume_verified']
                            and not r['flash_allowed'], 'Interrupted erase advanced transaction')
                    if reference is None:
                        reference=r
                    else:
                        require(r==reference,'Host inferred hidden erase outcome')
                    cases+=1
    return dict(cases_checked=cases,indistinguishable_host_outcomes=True,
                synthetic_small_packages=True,flash_allowed=False)
