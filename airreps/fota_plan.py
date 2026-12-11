"""Offline model of the 2020 SDK dual-FOTA queue; no live transport."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.firmware_check import check
from airreps.firmware_diff import load_original, LAYOUT
from airreps.workspace_status import START, LENGTH, SECTOR
from airreps.fota_codec import roundtrip
from airreps.fota_replay import replay
from airreps.workspace_compare import scenarios as workspace_scenarios, synthetic_snapshots
from airreps.transaction_guard import exercise
from airreps.reconciliation import exercise as exercise_reconciliation
from airreps.transaction_journal import inspect as inspect_journal
from airreps.integrated_replay import run as integrated_run, validate_faults, validate_control_faults, validate_erase_faults

APK_SHA256 = '33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b'
SIDES=('left','right')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def queue(agent, *, background=False):
    require(agent in SIDES,'Invalid agent side')
    partner=next(s for s in SIDES if s!=agent)
    stages=[]
    def add(side,name):
        stages.append(dict(side=side,role='agent' if side==agent else 'partner',stage=name))
    add(agent,'battery')
    if background: add(agent,'suspend_dsp')
    add(partner,'available_destinations')
    add(partner,'battery')
    if background: add(partner,'suspend_dsp')
    for side in (agent,partner):
        if side==partner: add(side,'available_destinations')
        for name in ('query_partition','fota_start','start_transaction','erase_status','compare_partition',
                     'unlock','erase','program','check_integrity','write_state'):
            add(side,name)
    for name in ('battery','stop','commit'):
        for side in (partner,agent): add(side,name)
    return stages


def simulate(packages, agent, *, fail_at=None, background=False):
    """Conservative full-transfer model. Not an emulator of device firmware."""
    require(set(packages)==set(SIDES),'Both physical-side packages required')
    stages=queue(agent,background=background)
    require(fail_at is None or 1<=fail_at<=len(stages),'Invalid failure stage')
    padded={}
    for side,data in packages.items():
        require(isinstance(data,bytes) and 0<len(data)<=LENGTH,'Package exceeds candidate workspace')
        n=(len(data)+SECTOR-1)//SECTOR*SECTOR
        require(n<=LENGTH,'Padded package exceeds candidate workspace')
        padded[side]=data+b'\xff'*(n-len(data))
    # Deliberately assume no reusable blocks in workspace. The actual device
    # contents are unknown; no optimization based on installed target sections.
    memory={s:None for s in SIDES}
    verified=set()
    marked=set()
    stopped=set()
    commits=[]
    completed=[]
    for i,step in enumerate(stages,1):
        side,name=step['side'],step['stage']
        if i==fail_at:
            return dict(agent=agent,completed_stages=len(completed),failed_stage=step,
                        simulated_commits=commits,simulated_integrity_sides=sorted(verified),
                        resume_verified=False,ambiguous_commit=bool(commits) or name=='commit',
                        simulation_complete=False,flash_allowed=False)
        if name=='erase':
            memory[side]=b'\xff'*len(padded[side])
        elif name=='program':
            require(memory[side]==b'\xff'*len(padded[side]),'Simulation requires erased workspace')
            memory[side]=padded[side]
        elif name=='check_integrity':
            require(memory[side]==padded[side] and digest(memory[side][:len(packages[side])])==digest(packages[side]),
                    'Simulated package integrity failed')
            verified.add(side)
        elif name=='write_state':
            require(side in verified,'Cannot mark unverified simulated package')
            marked.add(side)
        elif name=='stop':
            require(marked==set(SIDES),'Both sides must be marked before stop')
            stopped.add(side)
        elif name=='commit':
            require(verified==marked==stopped==set(SIDES),'Both simulated sides must pass before commit')
            commits.append(side)
        completed.append(step)
    return dict(agent=agent,completed_stages=len(completed),simulated_commits=commits,
                simulated_integrity_sides=sorted(verified),simulation_complete=True,
                resume_verified=False,ambiguous_commit=False,flash_allowed=False)


def build(archive,left,right,*,journal_dir=None):
    original=load_original(archive)
    checked=check(left,right)
    require(checked['target']=='V310.6.505.153','Only .153 target layout is covered by this backup')
    packages={side:Path(path).read_bytes() for side,path in zip(SIDES,(left,right))}
    details={}
    for side,data in packages.items():
        require(digest(data)==checked['package_sha256'][side],'Package changed after verification')
        require(set(original[side])==set(dict(LAYOUT)), 'Incomplete backup')
        padded=(len(data)+SECTOR-1)//SECTOR*SECTOR
        require(padded<=LENGTH and all(START>=addr+n or START+padded<=addr for addr,n in LAYOUT),
                'Candidate staging area overlaps backup target or is too small')
        details[side]=dict(package_sha256=digest(data),package_bytes=len(data),
                           simulated_padded_bytes=padded,sectors=padded//SECTOR,
                           pages_256=padded//256,capacity_after_padding=LENGTH-padded,
                           original_coverage_bytes=sum(len(b) for b in original[side].values()),
                           candidate_first_sector_sha256=digest(data[:SECTOR]),
                           erased_sector_sha256=digest(b'\xff'*SECTOR),
                           offline_page_roundtrip=[roundtrip(data),roundtrip(data,partner=True)],
                           offline_confirmation_replay=[replay(data),replay(data,partner=True)],
                           offline_workspace_scenarios=workspace_scenarios(data))
    if journal_dir is not None:
        journal_dir=Path(journal_dir)
        journal_dir.mkdir(mode=0o700,exist_ok=False)
    scenarios=[]
    for agent in SIDES:
        steps=queue(agent)
        ok=simulate(packages,agent)
        # Every stage boundary is a separate simulated failure, never an
        # automatic retry of a potentially ambiguous commit.
        failures=[simulate(packages,agent,fail_at=i) for i in range(1,len(steps)+1)]
        require(ok['simulation_complete'] and all(not r['simulation_complete'] and not r['flash_allowed'] for r in failures),
                'Offline failure model invalid')
        combined=integrated_run(packages,checked['package_sha256'],agent,
                                journal_path=journal_dir/(agent+'-agent.jsonl') if journal_dir is not None else None)
        require(combined['simulation_complete'] is True and
                combined['simulated_readback_sides']==['left','right'] and
                combined['simulated_commits']==ok['simulated_commits'] and
                combined['flash_allowed'] is False, 'Integrated offline replay failed')
        journal_report=None
        if journal_dir is not None:
            journal_report=inspect_journal(journal_dir/(agent+'-agent.jsonl'))
            require(journal_report['journal_state']=='complete' and
                    journal_report['package_sha256']==checked['package_sha256'] and
                    journal_report['stages_confirmed']==combined['stages_confirmed'] and
                    journal_report['simulated_commits']==combined['simulated_commits'] and
                    journal_report['flash_allowed'] is False, 'Offline journal readback mismatch')
        # Exercise a nontrivial mixed workspace with the actual input packages.
        # All snapshots are generated locally, never measured from earbuds.
        mixed_names={agent:'matching_prefix',next(s for s in SIDES if s!=agent):'dirty'}
        mixed=integrated_run(packages,checked['package_sha256'],agent,workspace_snapshots={
            side:synthetic_snapshots(packages[side])[name] for side,name in mixed_names.items()})
        require(mixed['simulation_complete'] is True and
                mixed['simulated_commits']==ok['simulated_commits'] and
                mixed['simulated_readback_sides']==['left','right'] and
                mixed['flash_allowed'] is False and mixed['resume_verified'] is False,
                'Mixed synthetic workspace replay failed')
        for side,name in mixed_names.items():
            expected=details[side]['offline_workspace_scenarios'][name]
            require(mixed['synthetic_workspace_comparisons'][side]==expected and
                    mixed['transfer_replays'][side]['confirmed_pages']==expected['modeled_program_pages'],
                    'Mixed workspace comparison/replay disagreement')
        scenarios.append(dict(agent=agent,stages=steps,success=ok,
                              offline_transaction_events=exercise(steps,checked['package_sha256']),
                              integrated_replay=combined,
                              retained_journal_inspection=journal_report,
                              mixed_synthetic_workspace=dict(states=mixed_names,replay=mixed),
                              failure_boundaries_checked=len(failures),
                              ambiguous_commit_boundaries=sum(r['ambiguous_commit'] for r in failures)))
    return dict(mode='offline_model_only',source_apk_sha256=APK_SHA256,
                source_method='Airoha1562FotaMgr.startUpdateDualFotaPartition',
                installed='31.6.505.23',target=checked['target'],archive_integrity_verified=True,
                catalog_hashes_match=True,workspace_candidate=dict(start=hex(START),length=LENGTH),
                physical_packages=details,scenarios=scenarios,
                integrated_fault_matrix=validate_faults(),
                integrated_control_fault_matrix=validate_control_faults(),
                integrated_erase_fault_matrix=validate_erase_faults(),
                synthetic_reconciliation_matrix=exercise_reconciliation(),
                target_coverage_complete=True,actual_workspace_contents_verified=False,
                upgrade_path_verified=False,transaction_verified=False,recovery_verified=False,
                flash_allowed=False,
                limitations=['2020 SDK queue model plus offline page frame codec, not a complete wire-level updater or firmware emulator',
                             'Live update branch, partial-skip behavior and state transitions not verified on S505',
                             'Padding and staging are simulated only; no BLE connection or device operation',
                             'No automatic resume after an ambiguous commit'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path)
    p.add_argument('left',type=Path)
    p.add_argument('right',type=Path)
    p.add_argument('--journal-dir',type=Path,help='Create a new directory for two private offline replay journals')
    a=p.parse_args()
    try:
        print(json.dumps(build(a.archive,a.left,a.right,journal_dir=a.journal_dir),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
