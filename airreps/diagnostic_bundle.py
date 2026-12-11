"""Single-session read-only diagnostics, with private locally sealed evidence.

The manifest detects accidental file changes, not malicious rewriting. No
new RACE requests, reconnect loops, firmware writes or recovery actions.
"""
import argparse
from datetime import datetime, timezone
import asyncio
import hashlib
import json
import logging
import math
import os
import platform
from pathlib import Path
import tempfile

from airreps.airreps_fota import require, decode_query, TWS_SEQUENCE
from airreps.devices import choose
from airreps.flash_probe import probe
from airreps.guarded_backup import guard
from airreps.range_backup import reference, bind
from airreps.fota_info import collect, new_report, summarize_queries
from airreps.diagnostic_readiness import evaluate
from airreps.link_check import observe

FORMAT='airreps-diagnostic-bundle-v1'
FILES=('probe.json','info.json','link.json')
LIMIT=1024*1024


def publish(root,name,value):
    raw=(json.dumps(value,indent=2,allow_nan=False)+'\n').encode('utf-8')
    require(len(raw)<=LIMIT,'Diagnostic report exceeds size limit')
    fd,tmp=tempfile.mkstemp(prefix='.partial-',dir=root)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp,root/name)
        if hasattr(os,'O_DIRECTORY'):
            d=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(d)
            finally:
                os.close(d)
        return dict(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
    finally:
        Path(tmp).unlink(missing_ok=True)


async def capture(client,timeout,refs,backup_root,raw,info,link,*,cycles=3,
                  workspace=False,workspace_hash=False):
    logging.info('Bundle 1/4: verify both live identities against reference')
    initial=await bind(client,timeout,refs)
    logging.info('Bundle 2/4: collect FOTA and battery observations')
    await collect(client,timeout,refs,info,initial=initial,workspace=workspace,
                  hash_root=backup_root if workspace_hash else None,raw_queries=raw)
    info['diagnostic_readiness']=evaluate(info)
    logging.info('Bundle 3/4: observe %d link cycles',cycles)
    await observe(client,timeout,refs,link,cycles=cycles,expected=initial)
    logging.info('Bundle 4/4: final reference binding')
    require(await bind(client,timeout,refs,expected=initial)==initial and client.is_connected,
            'Final bundle binding failed')


def read_json(path):
    require(path.is_file() and not path.is_symlink(),'Missing or unsafe diagnostic file')
    with path.open('rb') as f:
        raw=f.read(LIMIT+1)
    require(0<len(raw)<=LIMIT,'Invalid diagnostic file size')
    obj=json.loads(raw)
    require(isinstance(obj,dict),'Expected diagnostic JSON object')
    return obj,dict(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))


def validate_complete(reports):
    raw,info,link=(reports[name] for name in FILES)
    require(all(r.get('flash_allowed') is False for r in (raw,info,link)),
            'Invalid diagnostic safety flags')
    require(info.get('information_complete') is True and info.get('reference_binding_verified') is True
            and info.get('phase')=='complete' and not info.get('error')
            and link.get('observation_complete') is True and link.get('phase')=='complete'
            and not link.get('error'),'Incomplete diagnostic evidence')
    refs=info.get('reference_identity_sha256')
    require(isinstance(refs,dict) and set(refs)=={'left','right'}
            and all(isinstance(v,str) and len(v)==64 and
                    all(c in '0123456789abcdef' for c in v) for v in refs.values())
            and refs==link.get('reference_identity_sha256'),'Reference binding disagreement')
    queries=raw.get('queries')
    require(isinstance(queries,dict) and set(queries)==set(TWS_SEQUENCE),'Incomplete raw probe')
    decoded={}
    for name in TWS_SEQUENCE:
        entry=queries[name]
        require(isinstance(entry,dict) and isinstance(entry.get('hex'),str) and 'error' not in entry,
                'Invalid raw probe entry')
        decoded[name]=decode_query(name,bytes.fromhex(entry['hex']))
        require(all(entry.get(k)==v for k,v in decoded[name].items()),'Raw probe field disagreement')
    sides=tuple(decoded[k]['side'] for k in ('identity','identity_partner'))
    require(set(sides)=={'left','right'},'Invalid probe role mapping')
    versions=tuple(decoded[k]['version'] for k in ('version','version_partner'))
    require(versions==('31.6.505.23',)*2,'Unexpected installed versions')
    require(summarize_queries(decoded,(sides,versions))==info.get('sides'),'Raw and information sides disagree')
    require((link.get('agent_side'),link.get('partner_side'))==sides,'Link role mapping differs')
    battery=info.get('battery',{})
    require(battery.get('route_binding_verified') is True and
            (battery.get('agent_side'),battery.get('partner_side'))==sides,'Battery route binding differs')
    for key in ('role_0_percent_samples','partner_role_0_percent_samples'):
        values=battery.get(key)
        require(isinstance(values,list) and len(values)==2 and
                all(type(v) is int and 0<=v<=100 for v in values),'Invalid information battery samples')
    n=link.get('requested_cycles')
    cycles=link.get('cycles')
    require(type(n) is int and 1<=n<=10 and link.get('completed_cycles')==n and
            isinstance(cycles,list) and len(cycles)==n,'Invalid link cycle count')
    for i,c in enumerate(cycles,1):
        require(isinstance(c,dict) and type(c.get('index')) is int and c['index']==i and
                type(c.get('destination_pattern_matches')) is bool and
                all(type(c.get(k)) is int and 0<=c[k]<=100
                    for k in ('agent_role_0_percent','partner_role_0_percent')),
                'Invalid link cycle')
    timing=link.get('operation_timing')
    expected_counts=dict(initial_binding=1,destinations=n,battery_agent=n,
                         binding_after_agent=n,battery_partner=n,binding_after_partner=n)
    require(isinstance(timing,dict) and set(timing)==set(expected_counts),'Incomplete operation timings')
    for name,count in expected_counts.items():
        t=timing[name]
        require(isinstance(t,dict) and type(t.get('count')) is int and t['count']==count,
                'Invalid operation timing count')
        values=[t.get(k) for k in ('minimum_ms','median_ms','maximum_ms')]
        require(all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in values)
                and values==sorted(values),'Invalid operation timing range')
    return refs


def inspect(root):
    root=Path(root)
    require(root.is_dir() and not root.is_symlink(),'Invalid diagnostic directory')
    manifest,_=read_json(root/'manifest.json')
    require(manifest.get('format')==FORMAT and manifest.get('flash_allowed') is False
            and type(manifest.get('complete')) is bool and
            ((manifest.get('error') is None) if manifest['complete'] else
             isinstance(manifest.get('error'),str)), 'Invalid diagnostic manifest')
    entries=manifest.get('files')
    require(isinstance(entries,dict) and set(entries)==set(FILES),'Unexpected manifest files')
    require({p.name for p in root.iterdir()}==set(FILES)|{'manifest.json'},'Unexpected bundle directory contents')
    reports={}
    for name in FILES:
        reports[name],actual=read_json(root/name)
        require(actual==entries[name],'Diagnostic file digest or length mismatch: '+name)
    if manifest['complete']:
        validate_complete(reports)
    return dict(manifest=manifest,reports=reports,retained_file_integrity_verified=True,
                authenticity_verified=False,live_freshness_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('destination',type=Path,help='New private diagnostic directory')
    p.add_argument('--address')
    p.add_argument('--reference',type=Path,default=Path('backups/identity-sector-01'))
    p.add_argument('--out',type=Path,default=Path('backups/range-pilot-01'))
    p.add_argument('--timeout',type=float,default=15)
    p.add_argument('--connect-attempts',type=int,choices=range(1,6),default=1,help='Pre-query connection attempts only')
    p.add_argument('--verbose',action='store_true',help='Detailed BLE and raw packet logging')
    p.add_argument('--cycles',type=int,choices=range(1,11),default=3)
    p.add_argument('--workspace',action='store_true')
    p.add_argument('--workspace-hash',action='store_true')
    a=p.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s',datefmt='%H:%M:%S')
    logging.info('Read-only diagnostic bundle: keep both buds in open, unplugged case; keep Mac awake')
    raw=dict(flash_allowed=False)
    info=dict(new_report(),reconnects=0)
    link=dict(observation_complete=False,flash_allowed=False)
    reports=dict(zip(FILES,(raw,info,link)))
    status=0
    error=None
    started=datetime.now(timezone.utc).isoformat()
    try:
        require(0<a.timeout<=60,'Invalid timeout')
        require(a.out.is_dir(),'Use existing backup directory')
        refs=reference(a.reference)
        a.destination.mkdir(mode=0o700,exist_ok=False)
    except Exception as exc:
        print(json.dumps(dict(complete=False,error=f'{type(exc).__name__}: {exc}',flash_allowed=False)))
        return 1
    try:
        with guard(a.out):
            async def start():
                address=await choose(a.address)
                async def verify(client,timeout):
                    return await capture(client,timeout,refs,a.out,raw,info,link,cycles=a.cycles,
                                         workspace=a.workspace,workspace_hash=a.workspace_hash)
                await probe(address,a.timeout,a.connect_attempts,verifier=verify)
            asyncio.run(start())
        validate_complete(reports)
    except KeyboardInterrupt:
        status,error=130,'Cancelled'
    except Exception as exc:
        status,error=1,f'{type(exc).__name__}: {exc}'
        logging.error('Diagnostic bundle interrupted: %s',error)
    manifest=dict(format=FORMAT,complete=status==0,error=error,files={},flash_allowed=False,
                  tool_version=(Path(__file__).resolve().parent.parent/'VERSION').read_text().strip(),
                  python_version=platform.python_version(),platform=platform.system(),
                  started_utc=started,finished_utc=datetime.now(timezone.utc).isoformat(),
                  options=dict(cycles=a.cycles,timeout_seconds=a.timeout,workspace=a.workspace,
                               workspace_hash=a.workspace_hash))
    try:
        logging.info('Saving %s diagnostic bundle locally', 'complete' if status==0 else 'partial')
        for name,value in reports.items():
            manifest['files'][name]=publish(a.destination,name,value)
        publish(a.destination,'manifest.json',manifest)
        inspect(a.destination)
    except Exception as exc:
        print(json.dumps(dict(complete=False,error=f'Bundle publication/inspection failed: {exc}',flash_allowed=False)))
        return 1
    print(json.dumps(dict(manifest,destination=str(a.destination)),indent=2))
    return status
