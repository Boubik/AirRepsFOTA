"""Offline cross-check of captured diagnostics, pinned packages and original archive.

A report is evidence for manual review only. It cannot establish snapshot
freshness, vendor authentication, safe activation or recoverability.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.preflight import assess as assess_probe
from airreps.firmware_check import check
from airreps.firmware_diff import load_original
from airreps.diagnostic_readiness import evaluate
from airreps.workspace_status import workspace_record, START, LENGTH, SECTOR

SIDES=('left','right')
FIELDS=('selector','kind','unknown','candidate_start','candidate_length')


def layout(records):
    return sorted(tuple(r[k] for k in FIELDS) for r in records)


def missing_ranges(sections, originals):
    """Compute uncovered byte intervals, including gaps and trailing growth."""
    available=sorted((addr,addr+len(data)) for addr,data in originals.items())
    missing=[]
    for section in sections:
        start,end=section['start'],section['start']+section['length']
        cursor=start
        for a,b in available:
            if b<=cursor or a>=end:
                continue
            if a>cursor:
                missing.append(dict(start=hex(cursor),length=min(a,end)-cursor))
            cursor=max(cursor,min(b,end))
            if cursor==end:
                break
        if cursor<end:
            missing.append(dict(start=hex(cursor),length=end-cursor))
    return missing


def assess(probe_snapshot,info,archive,left,right):
    probe=assess_probe(probe_snapshot,left,right)
    firmware=check(left,right)
    require(probe['target_filename_version']==firmware['target'] and
            all(probe['sides'][s]['package_sha256']==firmware['package_sha256'][s] for s in SIDES),
            'Candidate changed between independent checks')
    original=load_original(archive)
    readiness=evaluate(info)
    reference={s:hashlib.sha256(original[s][0x14000][0x800:0x900]).hexdigest() for s in SIDES}
    reference_match=(info.get('reference_binding_verified') is True and
                     info.get('information_complete') is True and
                     info.get('phase')=='complete' and not info.get('error') and
                     info.get('reference_identity_sha256')==reference)
    details={}
    blockers=[]
    if not reference_match:
        blockers.append('diagnostic_reference_archive_binding_missing_or_mismatched')
    observed=info.get('sides')
    for side in SIDES:
        p=probe['sides'][side]
        d=observed.get(side,{}) if isinstance(observed,dict) else {}
        if not isinstance(d,dict):
            d={}
        matches=False
        try:
            matches=(p['installed']==d.get('version') and p['state_hex']==d.get('state_hex') and
                     layout(p['records'])==layout(d['candidate_partitions']))
        except (KeyError,TypeError):
            pass
        padded=(p['package_bytes']+SECTOR-1)//SECTOR*SECTOR
        fits=False
        try:
            candidate=workspace_record(p['records'])
            fits=(candidate['candidate_start']==START and padded<=LENGTH and
                  all(START+padded<=s['start'] or START>=s['start']+s['length']
                      for s in p['proposed_backup_ranges']))
        except (ValueError,TypeError,AttributeError):
            pass
        missing=missing_ranges(p['proposed_backup_ranges'],original[side])
        details[side]=dict(captured_fields_match=matches,probe_role=p['role'],
                           information_role=d.get('role'),package_bytes=p['package_bytes'],
                           padded_package_bytes=padded,known_workspace_fit= fits,
                           uncovered_target_ranges=missing,
                           uncovered_target_bytes=sum(r['length'] for r in missing))
        if not matches:
            blockers.append(side+'_captured_fields_mismatch')
        if not fits:
            blockers.append(side+'_candidate_workspace_fit_not_established')
        if missing:
            blockers.append(side+'_target_coverage_incomplete')
    # Each side may agree with its own captured information while the pair
    # disagrees with itself. Never treat such observations as consistent.
    if probe['sides']['left']['installed']!=probe['sides']['right']['installed']:
        blockers.append('paired_installed_versions_differ')
    if probe['sides']['left']['state_hex']!=probe['sides']['right']['state_hex']:
        blockers.append('paired_fota_states_differ')
    if layout(probe['sides']['left']['records'])!=layout(probe['sides']['right']['records']):
        blockers.append('paired_partition_layouts_differ')
    if not readiness['diagnostic_observations_consistent']:
        blockers.append('diagnostic_observations_not_consistent')
    checks_pass=not blockers
    blockers.extend(('snapshot_freshness_and_pair_binding_across_sessions_unverified',
                     'vendor_authenticity_unverified','upgrade_path_unverified',
                     'physical_power_and_fota_state_unverified','live_transaction_unverified',
                     'recovery_unverified'))
    return dict(scope='offline_combined_preflight',target=firmware['target'],
                package_sha256=firmware['package_sha256'],catalog_hashes_match=True,
                archive_integrity_verified=True,information_reference_matches_archive=reference_match,
                target_coverage_complete=all(not d['uncovered_target_ranges'] for d in details.values()),
                offline_cross_checks_pass=checks_pass,sides=details,diagnostic_readiness=readiness,
                blockers=blockers,snapshot_freshness_verified=False,
                vendor_authenticity_verified=False,upgrade_path_verified=False,
                power_readiness_verified=False,transaction_verified=False,
                recovery_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('probe_snapshot','information','archive','left','right'):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    try:
        result=assess(json.loads(a.probe_snapshot.read_text(encoding='utf-8')),
                      json.loads(a.information.read_text(encoding='utf-8')),
                      a.archive,a.left,a.right)
        print(json.dumps(result,indent=2))
        return 0 if result['offline_cross_checks_pass'] else 1
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
