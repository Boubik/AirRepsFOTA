"""Durable exchange journal for the isolated virtual updater.

No device I/O or resume. A planned request digest is recorded before apply,
and confirmation only after reply validation/readback. The external expected
head is needed to detect loss of a complete valid suffix. Hashes are not
authentication. Exclusive creation, single writer, private local file.
"""
import hashlib
import json
import os
from pathlib import Path
import re

from airreps.airreps_fota import require
from airreps.transaction_journal import canonical,chain,ZERO
from airreps.bullsuper_queue import queue
from airreps import modern_control as control,modern_response as response
from airreps.fota_codec import PAGE,BLANK,padded_package,encode_page
from airreps.workspace_status import START,SECTOR,LENGTH

SCHEMA='airreps-virtual-exchange-journal-v1'
SIDES=('left','right')
MAX_EXCHANGES=2*(LENGTH//PAGE+LENGTH//SECTOR)+32
MAX_BYTES=32*1024*1024


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def plan(packages,snapshots,agent,background,commit,needs_filesystem):
    """Derive an immutable expected exchange sequence from synthetic inputs."""
    targets={s:padded_package(packages[s]) for s in SIDES}
    rows=[]
    for phase in ('transfer','commit') if commit and not needs_filesystem else ('transfer',):
        for row in queue(phase,agent,background=background):
            side,stage=row['side'],row['stage']
            partner=row['role']=='partner'
            initial=snapshots[side]
            target=targets[side]
            require(type(initial) is bytes and len(initial)==len(target),'Invalid synthetic snapshot')
            def add(raw,address=None):
                rows.append(dict(exchange=len(rows)+1,stage=stage,side=side,address=address,
                                 request_sha256=sha(raw)))
            if stage=='erase':
                for i in range(0,len(target),SECTOR):
                    if initial[i:i+SECTOR] not in (bytes((255,))*SECTOR,target[i:i+SECTOR]):
                        add(response.erase_request(START+i,partner=partner),START+i)
            elif stage=='program':
                for base in range(0,len(target),SECTOR):
                    if initial[base:base+SECTOR]==target[base:base+SECTOR]:
                        continue
                    for i in range(base+SECTOR-PAGE,base-1,-PAGE):
                        if target[i:i+PAGE]!=BLANK:
                            add(encode_page(START+i,target[i:i+PAGE],partner=partner),START+i)
            elif stage in control.PROFILE_1562 and stage!='detach_reset':
                add(control.encode(stage,partner=partner))
    require(0<len(rows)<=MAX_EXCHANGES,'Virtual plan size exceeds bound')
    return rows


def digest_string(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None


def validate_header(h):
    require(set(h)=={'schema','agent','package_sha256','snapshot_sha256','background',
                    'commit_requested','needs_filesystem','plan'} and h['schema']==SCHEMA
            and h['agent'] in SIDES and all(type(h[k]) is bool for k in
                   ('background','commit_requested','needs_filesystem')), 'Invalid virtual journal header')
    for key in ('package_sha256','snapshot_sha256'):
        require(type(h[key]) is dict and set(h[key])==set(SIDES) and
                all(digest_string(x) for x in h[key].values()),'Invalid virtual journal digests')
    rows=h['plan']
    require(type(rows) is list and 0<len(rows)<=MAX_EXCHANGES,'Invalid virtual journal plan')
    for i,r in enumerate(rows,1):
        require(type(r) is dict and set(r)=={'exchange','stage','side','address','request_sha256'}
                and type(r['exchange']) is int and r['exchange']==i and
                r['stage'] in response.SUPPORTED and r['side'] in SIDES and
                digest_string(r['request_sha256']),'Invalid virtual planned exchange')
        if r['stage'] in ('erase','program'):
            response.check_address(r['address'],SECTOR if r['stage']=='erase' else PAGE)
        else:
            require(r['address'] is None,'Unexpected virtual control address')
    # Validate the nominal sequence of stage/side groups independently of
    # the stored digest values. Erase/program groups may contain zero rows.
    cursor=0
    phases=('transfer','commit') if h['commit_requested'] and not h['needs_filesystem'] else ('transfer',)
    for phase in phases:
        for row in queue(phase,h['agent'],background=h['background']):
            stage,side=row['stage'],row['side']
            if stage not in response.SUPPORTED:
                continue
            if stage in ('erase','program'):
                seen=set()
                while cursor<len(rows) and (rows[cursor]['stage'],rows[cursor]['side'])==(stage,side):
                    address=rows[cursor]['address']
                    require(address not in seen,'Duplicate virtual storage address')
                    seen.add(address)
                    cursor+=1
            else:
                require(cursor<len(rows) and (rows[cursor]['stage'],rows[cursor]['side'])==(stage,side),
                        'Virtual journal plan order mismatch')
                cursor+=1
    require(cursor==len(rows),'Extra virtual journal planned exchanges')


class Journal:
    def __init__(self,path,packages,hashes,snapshots,agent,background,commit,needs_filesystem):
        self.path=Path(path)
        self.header=dict(schema=SCHEMA,agent=agent,package_sha256=dict(hashes),
                         snapshot_sha256={s:sha(snapshots[s]) for s in SIDES},
                         background=background,commit_requested=commit,needs_filesystem=needs_filesystem,
                         plan=plan(packages,snapshots,agent,background,commit,needs_filesystem))
        validate_header(self.header)
        self.index=0
        self.head=ZERO
        self.size=0
        self.file=None

    def __enter__(self):
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        self.file=os.fdopen(fd,'wb')
        try:
            self.append('header',self.header)
            if hasattr(os,'O_DIRECTORY'):
                d=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY)
                try:
                    os.fsync(d)
                finally:
                    os.close(d)
        except BaseException:
            self.file.close()
            raise
        return self

    def __exit__(self,*args):
        self.file.close()

    def append(self,kind,payload):
        record=chain(self.index,self.head,kind,payload)
        raw=canonical(record)+bytes((10,))
        require(self.size+len(raw)<=MAX_BYTES,'Virtual journal size limit')
        require(self.file.write(raw)==len(raw),'Short virtual journal write')
        self.file.flush()
        os.fsync(self.file.fileno())
        self.head=record['sha256']
        self.index+=1
        self.size+=len(raw)

    def begin(self,pending,raw):
        event=dict(pending,request_sha256=sha(raw))
        require(1<=event['exchange']<=len(self.header['plan']) and
                event==self.header['plan'][event['exchange']-1],'Virtual journal request differs from plan')
        self.append('begin',event)

    def confirm(self,pending):
        self.append('confirm',dict(pending,request_sha256=self.header['plan'][pending['exchange']-1]['request_sha256']))

    def finish(self,report):
        self.append('terminal',dict(failed=report['failed'] is not None,
                                   attempted=report['attempted_exchanges'],
                                   confirmed=report['confirmed_exchanges']))


def inspect(path,*,expected_head=None,packages=None,snapshots=None):
    require((packages is None)==(snapshots is None),'Provide both synthetic plan inputs or neither')
    with Path(path).open('rb') as f:
        raw=f.read(MAX_BYTES+1)
    require(0<len(raw)<=MAX_BYTES and raw.endswith(bytes((10,))),'Empty, oversized or torn virtual journal')
    head=ZERO
    h=None
    pending=None
    confirmed=0
    terminal=None
    commits=set()
    for i,line in enumerate(raw.splitlines()):
        require(i<=2*MAX_EXCHANGES+1,'Virtual journal record limit')
        record=json.loads(line)
        require(type(record) is dict and set(record)=={'index','previous','kind','payload','sha256'}
                and type(record['index']) is int and record['index']==i and record['previous']==head
                and canonical(record)==line and record==chain(i,head,record['kind'],record['payload']),
                'Virtual journal chain or canonical record mismatch')
        head=record['sha256']
        kind,payload=record['kind'],record['payload']
        require(type(payload) is dict and terminal is None,'Invalid payload or record after terminal')
        if i==0:
            require(kind=='header','Missing virtual journal header')
            validate_header(payload)
            h=payload
        elif kind=='begin':
            require(pending is None and confirmed<len(h['plan']) and
                    payload==h['plan'][confirmed] and type(payload.get('exchange')) is int,
                    'Virtual journal begin mismatch')
            pending=payload
        elif kind=='confirm':
            require(pending is not None and payload==pending and type(payload.get('exchange')) is int,
                    'Virtual journal confirmation mismatch')
            if pending['stage']=='commit':
                commits.add(pending['side'])
            pending=None
            confirmed+=1
        elif kind=='terminal':
            require(set(payload)=={'failed','attempted','confirmed'} and type(payload['failed']) is bool
                    and type(payload['attempted']) is int and type(payload['confirmed']) is int
                    and payload['confirmed']==confirmed and payload['attempted']==confirmed+int(pending is not None)
                    and (payload['failed'] or (pending is None and confirmed==len(h['plan']))),
                    'Invalid virtual terminal record')
            terminal=payload
        else:
            raise ValueError('Unknown virtual journal record')
    require(h is not None,'Missing header')
    require(expected_head is None or (digest_string(expected_head) and head==expected_head),
            'Virtual journal head differs from external expectation')
    inputs_verified=False
    if packages is not None:
        require(set(packages)==set(snapshots)==set(SIDES),'Both synthetic plan inputs required')
        require({s:sha(packages[s]) for s in SIDES}==h['package_sha256'] and
                {s:sha(snapshots[s]) for s in SIDES}==h['snapshot_sha256'],
                'Virtual journal input digest mismatch')
        expected=plan(packages,snapshots,h['agent'],h['background'],h['commit_requested'],h['needs_filesystem'])
        require(expected==h['plan'],'Virtual journal plan differs from supplied inputs')
        inputs_verified=True
    state=('failed' if terminal['failed'] else 'complete') if terminal else (
        'interrupted_in_exchange' if pending else 'interrupted_between_exchanges')
    return dict(scope=SCHEMA,agent=h['agent'],package_sha256=h['package_sha256'],
                state=state,planned_exchanges=len(h['plan']),confirmed_exchanges=confirmed,
                pending_exchange=pending,host_confirmed_commit_sides=sorted(commits),
                retained_head_sha256=head,records_verified=i+1,
                external_head_matches=True if expected_head is not None else None,
                host_outcome_ambiguous=pending is not None,
                commit_requested=h['commit_requested'],filesystem_blocks_commit=h['commit_requested'] and h['needs_filesystem'],
                manual_review_required=state!='complete' or (h['commit_requested'] and h['needs_filesystem']),
                automatic_retries=0,resume_allowed=False,
                plan_matches_supplied_inputs=inputs_verified,
                plan_source_authenticated=False,actual_device_verified=False,
                activation_verified=False,recovery_verified=False,flash_allowed=False)


def exercise(run):
    """Check retained evidence at every virtual exchange interruption boundary."""
    from tempfile import TemporaryDirectory
    from airreps.virtual_update import SimulatedCrash,CRASH_POINTS
    packages={'left':b'L'*PAGE,'right':b'R'*PAGE}
    hashes={s:sha(v) for s,v in packages.items()}
    snapshots={s:bytes(SECTOR) for s in SIDES}
    count=ambiguous=confirmed_boundary=0
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        for agent in SIDES:
            n=len(plan(packages,snapshots,agent,False,True,False))
            for i in range(1,n+1):
                reports=[]
                for point in CRASH_POINTS:
                    p=root/f'{agent}-{i}-{point}.jsonl'
                    try:
                        run(packages,hashes,snapshots,agent,commit=True,journal_path=p,
                            crash_at=i,crash_point=point)
                    except SimulatedCrash:
                        pass
                    else:
                        raise ValueError('Virtual crash did not interrupt')
                    report=inspect(p)
                    require(report['confirmed_exchanges']==i-(point!='after_confirm')
                            and report['host_outcome_ambiguous']==(point!='after_confirm')
                            and report['manual_review_required'] and not report['resume_allowed']
                            and not report['flash_allowed'],'Virtual interruption evidence mismatch')
                    reports.append(report)
                    ambiguous+=report['host_outcome_ambiguous']
                    confirmed_boundary+=point=='after_confirm'
                    count+=1
                require(reports[0]==reports[1],'Loss before and after apply must be indistinguishable')
    return dict(crash_cases=count,ambiguous_pending_cases=ambiguous,
                confirmed_boundary_cases=confirmed_boundary,automatic_retries=0,
                actual_device_verified=False,flash_allowed=False)
