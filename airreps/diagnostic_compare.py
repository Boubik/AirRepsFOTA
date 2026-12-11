"""Compare validated diagnostic bundles without connecting to a device."""
import argparse
import json
from pathlib import Path
import statistics
import sys

from airreps.airreps_fota import require
from airreps.diagnostic_bundle import inspect
from airreps.combined_preflight import layout

SIDES=('left','right')


def compare(before,after):
    a,b=inspect(before),inspect(after)
    require(a['manifest']['complete'] and b['manifest']['complete'],
            'Two complete diagnostic bundles required')
    ai,bi=a['reports']['info.json'],b['reports']['info.json']
    al,bl=a['reports']['link.json'],b['reports']['link.json']
    require(ai['reference_identity_sha256']==bi['reference_identity_sha256'],
            'Bundles refer to different reference identities')
    changes={}
    for side in SIDES:
        x,y=ai['sides'][side],bi['sides'][side]
        fields={}
        for key in ('version','state_hex','role','model','hardware'):
            if x[key]!=y[key]:
                fields[key]=dict(before=x[key],after=y[key])
        if layout(x['candidate_partitions'])!=layout(y['candidate_partitions']):
            fields['partition_layout']=dict(before=x['candidate_partitions'],
                                            after=y['candidate_partitions'])
        changes[side]=fields
    battery={}
    for role in ('agent','partner'):
        key=role+'_role_0_percent'
        x=[c[key] for c in al['cycles']]
        y=[c[key] for c in bl['cycles']]
        battery[role]=dict(before=dict(minimum=min(x),maximum=max(x),median=statistics.median(x)),
                           after=dict(minimum=min(y),maximum=max(y),median=statistics.median(y)),
                           routed_to_same_reported_side=al[role+'_side']==bl[role+'_side'])
    destinations=dict(before_matches=sum(c['destination_pattern_matches'] for c in al['cycles']),
                      before_cycles=len(al['cycles']),
                      after_matches=sum(c['destination_pattern_matches'] for c in bl['cycles']),
                      after_cycles=len(bl['cycles']))
    timing={name:dict(before=al['operation_timing'][name],after=bl['operation_timing'][name],
                      median_delta_ms=round(bl['operation_timing'][name]['median_ms']-
                                            al['operation_timing'][name]['median_ms'],2))
            for name in al['operation_timing']}
    return dict(scope='offline_diagnostic_bundle_comparison',reference_digests_match=True,
                agent_changed=al['agent_side']!=bl['agent_side'],
                per_side_observed_changes=changes,battery_route_observations=battery,
                destination_pattern_observations=destinations,operation_timing_comparison=timing,
                physical_battery_mapping_verified=False,chronology_verified=False,
                actual_device_state_verified=False,recovery_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('before',type=Path)
    p.add_argument('after',type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(compare(a.before,a.after),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0


def inspect_main():
    p=argparse.ArgumentParser(description='Inspect retained private diagnostic bundle offline')
    p.add_argument('bundle',type=Path)
    a=p.parse_args()
    try:
        r=inspect(a.bundle)
        # Do not print raw captured identity or reference data by default.
        print(json.dumps({k:v for k,v in r.items() if k!='reports'},indent=2))
        return 0 if r['manifest']['complete'] else 1
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
