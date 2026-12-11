"""Append-only synthetic stage journal; inspection never resumes a transaction.

Single writer, local filesystem, no device access. SHA256 chaining detects
accidental corruption of retained records, not malicious edits or loss of a
whole valid suffix. A complete line and fsync are required for each record.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.transaction_guard import Transaction, Event, MUTATING_STAGES

SCHEMA='airreps-offline-stage-journal-v1'
MAX_BYTES=256*1024
ZERO='0'*64


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def chain(index,previous,kind,payload):
    body=dict(index=index,previous=previous,kind=kind,payload=payload)
    return dict(body,sha256=hashlib.sha256(canonical(body)).hexdigest())


class Journal:
    def __init__(self,path,agent,hashes):
        from airreps.fota_plan import queue
        Transaction(queue(agent),hashes,'integrated-model')
        self.path=Path(path)
        self.agent=agent
        self.hashes=dict(hashes)
        self.index=0
        self.previous=ZERO
        self.file=None

    def __enter__(self):
        # Exclusive creation, private mode, never reopen an existing journal.
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        self.file=os.fdopen(fd,'wb')
        try:
            self.append('header',dict(schema=SCHEMA,agent=self.agent,hashes=self.hashes))
            # Persist directory entry on platforms with directory descriptors.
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
        record=chain(self.index,self.previous,kind,payload)
        raw=canonical(record)+b'\n'
        self.file.write(raw)
        self.file.flush()
        os.fsync(self.file.fileno())
        self.previous=record['sha256']
        self.index+=1

    def begin(self,event):
        self.append('begin',asdict(event))

    def confirm(self,event):
        self.append('confirm',asdict(event))

    def abort(self):
        self.append('abort',{})


def inspect(path, *, expected_head=None):
    """Validate complete retained records and reconstruct only a report."""
    from airreps.fota_plan import queue
    with open(path,'rb') as f:
        raw=f.read(MAX_BYTES+1)
    require(0<len(raw)<=MAX_BYTES and raw.endswith(b'\n'),
            'Empty, oversized or torn journal')
    previous=ZERO
    tx=None
    agent=None
    for index,line in enumerate(raw.splitlines()):
        try:
            record=json.loads(line)
        except (ValueError,UnicodeError) as exc:
            raise ValueError('Invalid journal JSON') from exc
        require(isinstance(record,dict) and set(record)=={'index','previous','kind','payload','sha256'},
                'Invalid journal record')
        require(type(record['index']) is int and record['index']==index and
                record['previous']==previous and line==canonical(record) and
                record==chain(index,previous,record['kind'],record['payload']),
                'Journal chain or canonical encoding mismatch')
        previous=record['sha256']
        kind,payload=record['kind'],record['payload']
        require(isinstance(payload,dict),'Invalid journal payload')
        if index==0:
            require(kind=='header' and set(payload)=={'schema','agent','hashes'}
                    and payload['schema']==SCHEMA,'Invalid journal header')
            agent=payload['agent']
            tx=Transaction(queue(agent),payload['hashes'],'integrated-model')
            continue
        require(tx is not None and tx.failed is None and tx.index<len(tx.steps),
                'Record after terminal transaction')
        if kind=='begin':
            require(payload==asdict(tx.begin()) and type(payload.get('index')) is int
                    and type(payload.get('status')) is int,'Journal begin mismatch')
        elif kind=='confirm':
            require(tx.pending is not None and set(payload)==set(asdict(tx.pending))
                    and type(payload.get('index')) is int and type(payload.get('status')) is int,
                    'Missing or invalid confirmation')
            require(tx.accept(Event(**payload)),'Journal confirmation rejected')
        elif kind=='abort':
            require(payload=={} and tx.pending is not None,'Invalid abort record')
            tx.cancel('fota_fail')
        else:
            raise ValueError('Unknown journal record type')
    require(tx is not None,'Missing journal header')
    require(expected_head is None or (isinstance(expected_head,str) and expected_head==previous),
            'Journal retained head differs from external expectation')
    pending=asdict(tx.pending) if tx.pending is not None else None
    next_stage=queue(agent)[tx.index] if tx.index<len(tx.steps) else None
    report=tx.report()
    complete=report['simulation_complete']
    terminal=tx.failed is not None
    if pending is not None:
        ambiguous=bool(tx.committed) or tx.pending.stage in MUTATING_STAGES
    else:
        ambiguous=report['ambiguous_mutation'] or (not complete and bool(tx.committed))
    state='complete' if complete else 'aborted' if terminal else 'interrupted_in_stage' if pending else 'interrupted_between_stages'
    return dict(report,source=SCHEMA,agent=agent,package_sha256=dict(tx.hashes),
                journal_state=state,pending_stage=pending,next_unconfirmed_stage=next_stage,
                records_verified=index+1,retained_head_sha256=previous,
                retained_head_matches_expected=True if expected_head is not None else None,
                ambiguous_mutation=ambiguous,
                requires_reconciliation=not complete and (tx.mutation_confirmed or ambiguous),
                journal_authenticity_verified=False,suffix_loss_detectable=False,
                actual_device_verified=False,recovery_verified=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('journal',type=Path)
    p.add_argument('--expected-head',help='Compare against an independently retained final record SHA256')
    a=p.parse_args()
    try:
        print(json.dumps(inspect(a.journal,expected_head=a.expected_head),indent=2))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0
