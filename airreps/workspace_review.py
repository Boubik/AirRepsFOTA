"""Review real retained workspace observations against pinned candidate packages.

Historical digests are evidence, not a current snapshot or a permission to
skip, erase, program, resume or activate. No transport, mutation frames or
device commands. The FF tail is an explicit comparison reference, not a
requirement to change flash beyond the padded package.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.firmware_check import check
from airreps.firmware_diff import load_original
from airreps.recovery_review import compare_original_sections
from airreps.fota_codec import padded_package,PAGE,BLANK
from airreps.workspace_hash import WINDOWS,WIDE_SAMPLE
from airreps.workspace_status import START,LENGTH,SECTOR,workspace_record
from airreps.workspace_map_progress import MapProgress
from airreps.diagnostic_readiness import evaluate

SIDES=('left','right')
MAX_REPORT=256*1024


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_report(path):
    with Path(path).open('rb') as f:
        raw=f.read(MAX_REPORT+1)
    require(0<len(raw)<=MAX_REPORT,'Invalid map report size')
    return json.loads(raw),sha(raw)


def validate_map(report,root,refs):
    require(report.get('information_complete') is True and
            report.get('reference_binding_verified') is True and
            report.get('phase')=='complete' and not report.get('error') and
            report.get('flash_allowed') is False and
            report.get('reference_identity_sha256')==refs,'Incomplete or mismatched map report')
    require(evaluate(report)['diagnostic_observations_consistent'],'Inconsistent diagnostic report')
    sides=report['sides']
    require(all(sides[s]['state_hex']=='ffff' for s in SIDES),'Unsupported baseline FOTA state')
    for s in SIDES:
        workspace_record(sides[s]['candidate_partitions'])
    recorded=report['workspace_hash_map']
    require(recorded.get('scope')=='historical_multi_session_digest_observations' and
            recorded.get('current_session_final_binding_verified') is True and
            recorded.get('digest_coverage_complete') is True,'Complete historical map and final binding required')
    for k in ('route_binding_verified','atomic_snapshot_verified','live_freshness_verified',
              'checkpoint_authenticity_verified','workspace_independent_readback_verified','resume_verified','flash_allowed'):
        require(recorded.get(k) is False,'Unsupported map claim: '+k)
    root=Path(root)
    require(root.is_dir() and not root.is_symlink() and (root/'observations.json').is_file(),
            'Existing map checkpoint directory required')
    progress=MapProgress(root,refs,sides,WINDOWS,WIDE_SAMPLE)
    rebuilt=progress.snapshot()
    for k in ('scope','sides','observed_windows','total_windows','window_count_per_side',
              'window_length','covered_bytes_per_side','digest_coverage_complete',
              'all_windows_match_erased_digest','all_windows_repeat_match','observation_sessions'):
        require(recorded.get(k)==rebuilt[k],'Map report differs from checkpoint: '+k)
    require(recorded.get('current_session') in {r['session'] for s in SIDES for r in rebuilt['sides'][s]['windows']},
            'Final session not represented in completed map')
    require(rebuilt['digest_coverage_complete'] and rebuilt['covered_bytes_per_side']==LENGTH,
            'Incomplete workspace coverage')
    # Fresh calibration anchors in the last session must agree with saved anchors.
    calibration=report['workspace_hash']
    require(calibration.get('calibration_verified') is True and calibration.get('route_binding_verified') is True,
            'Final calibration not bound')
    for s in SIDES:
        row=calibration['sides'][s]
        require(row.get('role')==sides[s]['role'] and row.get('sampled_address')==hex(START)
                and row.get('sampled_length')==WIDE_SAMPLE
                and row.get('calibration_matches_checkpoint_and_live_read') is True
                and row.get('repeat_matches') is True
                and row.get('workspace_sha256')==progress.get(s,START)['sha256'],
                'Final calibration anchor mismatch')
    return rebuilt


def compare_windows(package,rows):
    """Derive candidate digests and conservative historical sector estimates."""
    target=padded_package(package)
    expected=target+b'\xff'*(LENGTH-len(target))
    blank=hashlib.sha256(b'\xff'*WIDE_SAMPLE).hexdigest()
    require([r['address'] for r in rows]==[hex(a) for a in WINDOWS] and
            all(r['length']==WIDE_SAMPLE for r in rows),'Wrong window coverage')
    claims=[set() for _ in range(LENGTH//SECTOR)]
    details=[]
    for address,row in zip(WINDOWS,rows):
        off=address-START
        wanted=sha(expected[off:off+WIDE_SAMPLE])
        observed=row['sha256']
        match=observed==wanted
        erased=observed==blank
        for i in range(off//SECTOR,(off+WIDE_SAMPLE)//SECTOR):
            if erased: claims[i].add('erased')
            if match: claims[i].add('target')
            if not erased and not match: claims[i].add('unknown')
        details.append(dict(address=hex(address),length=WIDE_SAMPLE,observed_sha256=observed,
                            expected_candidate_ff_tail_sha256=wanted,
                            matches_candidate_ff_tail=match,matches_erased=erased,
                            padded_package_bytes_covered=max(0,min(WIDE_SAMPLE,len(target)-off))))
    sectors=dict(historical_matches_target=0,historical_erased_needs_program=0,
                 unknown_or_conflicting=0)
    estimated_pages=0
    for off in range(0,len(target),SECTOR):
        sector=target[off:off+SECTOR]
        c=claims[off//SECTOR]
        # An overlapping unknown window cannot establish a conflicting byte,
        # but do not use it as a reason to skip. Disagreement is manual review.
        if not c or 'unknown' in c or ('target' in c and 'erased' in c and sector!=b'\xff'*SECTOR):
            sectors['unknown_or_conflicting']+=1
        elif 'target' in c or ('erased' in c and sector==b'\xff'*SECTOR):
            sectors['historical_matches_target']+=1
        elif 'erased' in c:
            sectors['historical_erased_needs_program']+=1
            estimated_pages+=sum(sector[i:i+PAGE]!=BLANK for i in range(0,SECTOR,PAGE))
        else:
            sectors['unknown_or_conflicting']+=1
    return dict(package_bytes=len(package),padded_package_bytes=len(target),
                padded_package_sha256=sha(target),comparison_ff_tail_bytes=LENGTH-len(target),
                full_reference_sha256=sha(expected),package_sectors=len(target)//SECTOR,
                historical_sector_classification=sectors,
                nonblank_pages_if_entire_package_erased=sum(target[i:i+PAGE]!=BLANK for i in range(0,len(target),PAGE)),
                estimated_program_pages_in_observed_erased_nonmatching_sectors=estimated_pages,
                all_windows_match_candidate_ff_tail=all(r['matches_candidate_ff_tail'] for r in details),
                all_windows_match_erased_digest=all(r['matches_erased'] for r in details),
                windows=details,live_skip_allowed=False,program_allowed=False)


def review(report_path,map_root,original,second,left,right):
    report,report_hash=load_report(report_path)
    checked=check(left,right)
    require(checked['target']=='V310.6.505.153','Only backed-up .153 candidate supported')
    images=load_original(original)
    refs={s:sha(images[s][0x14000][0x800:0x900]) for s in SIDES}
    backup=compare_original_sections(original,second,refs)
    require(backup['all_backed_up_bytes_match'],'Original archive comparison failed')
    observed=validate_map(report,map_root,refs)
    result={}
    for side,path in zip(SIDES,(left,right)):
        with Path(path).open('rb') as f:
            package=f.read(LENGTH+1)
        require(sha(package)==checked['package_sha256'][side],'Package changed during review')
        result[side]=compare_windows(package,observed['sides'][side]['windows'])
    return dict(scope='offline_historical_workspace_candidate_review',target=checked['target'],
                package_sha256=checked['package_sha256'],report_sha256=report_hash,
                map_checkpoint_consistent=True,archive_reference_matches=True,
                original_archives_byte_match=True,covered_original_bytes_per_side=backup['covered_bytes_per_side'],
                historical_coverage_complete=True,observation_sessions=observed['observation_sessions'],
                all_observed_windows_erased=observed['all_windows_match_erased_digest'],
                sides=result,live_freshness_verified=False,atomic_snapshot_verified=False,
                post_program_integrity_verified=False,skip_allowed=False,automatic_resume_allowed=False,
                activation_verified=False,recovery_verified=False,flash_allowed=False,
                blockers=['fresh_workspace_and_transaction_state_required','actual_program_response_and_integrity_semantics_unverified',
                          'vendor_authenticity_and_upgrade_path_unverified','physical_power_and_state_semantics_unverified',
                          'activation_and_independent_recovery_unverified'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('report','map_root','original','second','left','right'):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(review(a.report,a.map_root,a.original,a.second,a.left,a.right),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
