"""Connect the legacy queue model to the page replay, entirely offline.

Only the program and integrity stages consume actual data-plane evidence.
All other confirmations are synthetic. No live transaction or recovery API.
"""
from dataclasses import replace
import hashlib

from airreps.airreps_fota import require
from airreps.fota_codec import BLANK, PAGE, padded_package
from airreps.fota_replay import replay, FAULTS
from airreps.transaction_guard import Transaction


def run(packages, hashes, agent, *, fault_side=None, fault=None, fault_at=None):
    # Lazy import avoids a module-level dependency cycle.
    from airreps.fota_plan import queue
    require(set(packages)==set(hashes)=={'left','right'}, 'Both physical packages required')
    require(agent in packages, 'Invalid agent')
    require((fault_side is None and fault is None and fault_at is None) or
            (fault_side in packages and fault in FAULTS), 'Invalid fault selection')
    expected_pages={}
    for side,data in packages.items():
        padded=padded_package(data)
        require(hashlib.sha256(data).hexdigest()==hashes[side], 'Physical package digest mismatch')
        expected_pages[side]=sum(padded[i:i+PAGE]!=BLANK for i in range(0,len(padded),PAGE))
    tx=Transaction(queue(agent),hashes,'integrated-model')
    transfers={}
    evidence={}
    erased=set()
    failure_stage=None
    error=None
    for _ in tx.steps:
        event=tx.begin()
        side=event.side
        if event.stage=='erase':
            erased.add(side)
        elif event.stage=='program':
            require(side in erased and side not in transfers, 'Program without modeled erase or duplicate program')
            r=replay(packages[side],partner=event.role=='partner',
                     fault=fault if side==fault_side else None,
                     fault_at=fault_at if side==fault_side else None)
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
    report=tx.report()
    return dict(report,agent=agent,transfer_replays=transfers,
                simulated_readback_sides=sorted(evidence),failure_stage=failure_stage,
                data_plane_error=error,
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
