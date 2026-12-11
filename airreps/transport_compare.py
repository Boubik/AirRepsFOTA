"""Compare raw BLE and Classic diagnostic observations by physical side."""
import argparse
import json
from pathlib import Path
import sys

from airreps.airreps_fota import TWS_SEQUENCE,decode_query,require
from airreps.fota_info import summarize_queries
from airreps.combined_preflight import layout

def checked(report):
    q=report.get('queries')
    require(report.get('flash_allowed') is False and isinstance(q,dict) and set(q)==set(TWS_SEQUENCE),
            'Complete read-only TWS evidence required')
    decoded={}
    for name in TWS_SEQUENCE:
        entry=q[name]
        require(isinstance(entry,dict) and 'error' not in entry and isinstance(entry.get('hex'),str),
                'Incomplete raw response')
        decoded[name]=decode_query(name,bytes.fromhex(entry['hex']))
        require(all(entry.get(k)==v for k,v in decoded[name].items()),'Decoded response mismatch')
    sides=tuple(decoded[n]['side'] for n in ('identity','identity_partner'))
    versions=tuple(decoded[n]['version'] for n in ('version','version_partner'))
    require(set(sides)=={'left','right'} and versions==('31.6.505.23',)*2,'Unexpected pair/version')
    return decoded,summarize_queries(decoded,(sides,versions))


def compare(ble,classic):
    require(classic.get('transport')=='classic_rfcomm_experimental' and
            classic.get('information_complete') is True,'Complete Classic report required')
    a,x=checked(ble)
    b,y=checked(classic)
    per_side={}
    for side in ('left','right'):
        p,q=x[side],y[side]
        per_side[side]=dict(ble_role=p['role'],classic_role=q['role'],
                            version_matches=p['version']==q['version'],
                            state_matches=p['state_hex']==q['state_hex'],
                            layout_matches=layout(p['candidate_partitions'])==layout(q['candidate_partitions']))
    return dict(scope='offline_transport_observation_comparison',
                build_strings_match=a['build']['strings']==b['build']['strings'],
                sides=per_side,role_swap_observed=x['left']['role']!=y['left']['role'],
                same_physical_pair_verified=False,transport_equivalence_verified=False,
                freshness_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ble',type=Path)
    p.add_argument('classic',type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(compare(json.loads(a.ble.read_text()),json.loads(a.classic.read_text())),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0
