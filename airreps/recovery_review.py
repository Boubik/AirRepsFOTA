"""Read-only review of two retained post-event diagnostic captures.

Use the existing probe command in two separate sessions. This review never
transmits, resets, retries, restores, or changes a backup. Identity metadata
is compared with the sealed pre-event baseline, not a physical identity
attestation. The expected version is an explicit observation label, not
inferred from a firmware filename.
"""
import argparse
import json
from pathlib import Path
import re
import sys

from airreps.airreps_fota import TWS_SEQUENCE,decode_query,require
from airreps.diagnostic_bundle import inspect,read_json
from airreps.combined_preflight import layout

SIDES=('left','right')


def decode_snapshot(report):
    require(isinstance(report,dict) and report.get('flash_allowed') is False,
            'Read-only probe report required')
    q=report.get('queries')
    require(isinstance(q,dict) and set(q)==set(TWS_SEQUENCE),
            'Complete raw TWS probe required')
    d={}
    for name in TWS_SEQUENCE:
        entry=q[name]
        require(isinstance(entry,dict) and 'error' not in entry,'Failed probe entry')
        raw=entry.get('hex')
        require(type(raw) is str and 0<len(raw)<=65539*2 and len(raw)%2==0
                and re.fullmatch('[0-9a-fA-F]+',raw) is not None,'Invalid raw probe hex')
        decoded=decode_query(name,bytes.fromhex(raw))
        require(all(entry.get(k)==v for k,v in decoded.items()),'Raw and decoded probe disagree')
        d[name]=decoded
    result={}
    for suffix in ('','_partner'):
        i=d['identity'+suffix]
        side=i['side']
        require(side not in result,'Duplicate reported side')
        result[side]=dict(role=i['role'],metadata=i['metadata_hex'],
                          model=i['model'],hardware=i['hardware'],
                          version=d['version'+suffix]['version'],
                          state_hex=d['state'+suffix]['state_hex'],
                          partition_layout=layout(d['tws_partition'+suffix]['records']))
    require(set(result)==set(SIDES),'Both sides required')
    return result


def review(baseline,first,second,*,expected_version=None):
    """Compare by reported side, allowing role changes between captures.

    Inputs are retained reports, not necessarily independent or fresh.
    Never interpret raw FOTA state or use a version match as restore proof.
    """
    original=decode_snapshot(baseline)
    require(all(x['version']=='31.6.505.23' for x in original.values()),
            'Expected original .23 baseline')
    require(expected_version is None or (type(expected_version) is str and
            re.fullmatch(r'V?\d+(?:\.\d+){3}',expected_version) is not None and
            expected_version!='31.6.505.23'),'Expected distinct explicit candidate version label')
    a,b=decode_snapshot(first),decode_snapshot(second)
    result={}
    identities=True
    consistent=True
    for s in SIDES:
        x,y,z=original[s],a[s],b[s]
        identity=all(y[k]==z[k]==x[k] for k in ('metadata','model','hardware'))
        stable=all(y[k]==z[k] for k in ('version','state_hex','partition_layout'))
        identities &= identity
        consistent &= stable
        result[s]=dict(baseline_version=x['version'],first_version=y['version'],second_version=z['version'],
                       first_state_hex=y['state_hex'],second_state_hex=z['state_hex'],
                       reported_identity_fields_match_baseline=identity,
                       observations_match=stable,
                       partition_layout_matches_baseline=y['partition_layout']==z['partition_layout']==x['partition_layout'],
                       role_changed_between_captures=y['role']!=z['role'])
    versions={b[s]['version'] for s in SIDES}
    if not identities:
        classification='reported_identity_fields_changed'
    elif not consistent:
        classification='observations_changed'
    elif len(versions)!=1:
        classification='mixed_version_labels'
    elif not all(v['partition_layout_matches_baseline'] for v in result.values()):
        classification='partition_layout_changed'
    elif versions=={'31.6.505.23'}:
        classification='both_original_version_labels_observed'
    elif expected_version is not None and versions=={expected_version}:
        classification='both_expected_version_labels_observed'
    else:
        classification='both_other_version_labels_observed'
    return dict(scope='retained_read_only_recovery_review',
                classification=classification,expected_version_label=expected_version,
                sides=result,reported_identity_fields_match_baseline=identities,
                repeated_observations_match=consistent,
                actual_physical_pair_verified=False,capture_independence_verified=False,
                live_freshness_verified=False,installed_image_integrity_verified=False,
                fota_state_semantics_verified=False,activation_verified=False,
                independent_recovery_verified=False,automatic_retries=0,
                resume_verified=False,flash_allowed=False,manual_review_required=True)



def compare_original_sections(original_archive,observed_archive,refs):
    """Check two separately retained .23 archives at every backed-up address.

    The original loader checks the fixed coverage, per-section hashes, and
    identity markers. Bind the reference archive to the baseline bundle.
    Never treat old/reused checkpoints or matching bytes as a live restore.
    """
    from airreps.firmware_diff import LAYOUT,load_original,difference,sha
    original_archive,observed_archive=map(Path,(original_archive,observed_archive))
    require(not original_archive.samefile(observed_archive),'Use distinct archive files')
    a=load_original(original_archive)
    b=load_original(observed_archive)
    def identity(images):
        return {s:sha(images[s][0x14000][0x800:0x900]) for s in SIDES}
    require(identity(a)==refs,'Original archive differs from baseline reference')
    matched=identity(b)==refs
    sections={}
    if matched:
        for side in SIDES:
            sections[side]=[dict(address=hex(addr),**difference(a[side][addr],b[side][addr]))
                            for addr,_ in LAYOUT]
    return dict(scope='retained_original_section_byte_comparison',
                archive_integrity_verified=True,reference_identity_matches=matched,
                per_side=sections,all_backed_up_bytes_match=matched and all(
                    x['identical'] for side in SIDES for x in sections[side]),
                covered_bytes_per_side=sum(n for _,n in LAYOUT),
                archive_independence_verified=False,live_freshness_verified=False,
                full_flash_verified=False,restore_executed=False,
                recovery_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline_bundle',type=Path)
    p.add_argument('first_probe',type=Path)
    p.add_argument('second_probe',type=Path)
    p.add_argument('--expected-version',help='Exact candidate version label, if independently established')
    p.add_argument('--original-archive',type=Path)
    p.add_argument('--observed-archive',type=Path)
    a=p.parse_args()
    try:
        require((a.original_archive is None)==(a.observed_archive is None),
                'Provide both original and observed archives')
        baseline=inspect(a.baseline_bundle)
        require(baseline['manifest']['complete'] is True,'Complete sealed original baseline required')
        require(not a.first_probe.samefile(a.second_probe),'Use two separately captured probe files')
        first,_=read_json(a.first_probe)
        second,_=read_json(a.second_probe)
        r=review(baseline['reports']['probe.json'],first,second,expected_version=a.expected_version)
        if a.original_archive is not None:
            require(r['classification']=='both_original_version_labels_observed',
                    'Archive comparison requires consistent original version labels')
            r['retained_section_comparison']=compare_original_sections(a.original_archive,a.observed_archive,
                        baseline['reports']['info.json']['reference_identity_sha256'])
        print(json.dumps(r,indent=2))
        # Even consistent observations are NOT proof of recovery. Changed
        # identity, unstable state or mixed versions demand manual review.
        consistent=r['classification'] in ('both_original_version_labels_observed',
                                            'both_expected_version_labels_observed')
        if 'retained_section_comparison' in r:
            consistent=consistent and r['retained_section_comparison']['all_backed_up_bytes_match']
        return 0 if consistent else 1
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
