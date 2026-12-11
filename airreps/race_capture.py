"""Offline RACE capture classification; never transmits or reconstructs writes.

Input JSONL records are ordered BLE payload chunks: {"direction":"tx"|"rx",
"hex":"..."}. One file represents one connection. GATT fragmentation is
reassembled independently per direction. This is not a btsnoop reader and
does not infer request/reply pairing, device identity or transaction success.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

from airreps.airreps_fota import require, decode_query
from airreps.outbound_policy import validate as validate_outbound
from airreps.race_catalog import describe

MAX_INPUT=16*1024*1024
MAX_CHUNK=65539
MAX_RECORDS=100000
MAX_FRAMES=100000
TYPES={'tx':(0x5a,), 'rx':(0x5b,0x5d)}


def header(raw,direction):
    require(len(raw)>=6 and raw[0]==5 and raw[1] in TYPES[direction]
            and len(raw)==4+int.from_bytes(raw[2:4],'little'),
            'Unexpected RACE frame header, direction or length')
    return int.from_bytes(raw[4:6],'little')


class Stream:
    def __init__(self,direction):
        self.direction=direction
        self.buffer=bytearray()

    def feed(self,chunk):
        require(type(chunk) is bytes and 0<len(chunk)<=MAX_CHUNK,'Invalid capture chunk')
        self.buffer.extend(chunk)
        frames=[]
        while len(self.buffer)>=4:
            require(self.buffer[0]==5 and self.buffer[1] in TYPES[self.direction],
                    'Invalid stream header/direction; no resynchronization attempted')
            n=4+int.from_bytes(self.buffer[2:4],'little')
            require(6<=n<=MAX_CHUNK,'Invalid stream frame length')
            if len(self.buffer)<n:
                break
            frames.append(bytes(self.buffer[:n]))
            del self.buffer[:n]
        return frames


def classify(raw,direction):
    cid=header(raw,direction)
    inner=raw
    route='direct'
    if cid==0x0d01:
        if direction=='rx' and raw[1]==0x5b and len(raw)==7:
            return dict(direction=direction,route='relay_envelope',command_id='0x0d01',
                        name='relay_ack',kind='ack',evidence='relay_status_byte_only',
                        frame_bytes=len(raw),payload_bytes=1,status_byte=raw[6],
                        outbound_profile_allowed=None,flash_allowed=False)
        require(len(raw)>=14 and raw[6:8]==b'\x05\x07','Unknown relay envelope')
        inner=raw[8:]
        cid=header(inner,direction)
        require(cid!=0x0d01,'Nested relay not supported')
        route='relay'
    profile=describe(cid)
    allowed=None
    if direction=='tx':
        try:
            validate_outbound(raw)
            allowed=True
        except ValueError:
            allowed=False
    result=dict(direction=direction,route=route,command_id=f'0x{cid:04x}',
                kind={0x5a:'request',0x5b:'response',0x5d:'notification'}[inner[1]],
                frame_bytes=len(raw),payload_bytes=len(inner)-6,
                outbound_profile_allowed=allowed,**profile,flash_allowed=False)
    # Decode only the exact known diagnostic state response profile. No
    # inference from state bytes, ACKs, or absence of a response.
    if direction=='rx' and cid==0x1c04 and inner[1]==0x5d:
        try:
            state=decode_query('state_partner' if route=='relay' else 'state',raw)
            result['state_observation']=dict(raw_state_hex=state['state_hex'],
                                             semantics_verified=False)
        except ValueError:
            result['state_decode_error']=True
    return result


def analyze(records):
    from airreps.race_correlation import Correlator
    correlation=Correlator()
    streams={d:Stream(d) for d in TYPES}
    counts=Counter()
    states=[]
    frames=0
    input_records=0
    decoded_bytes=0
    for index,entry in enumerate(records,1):
        require(index<=MAX_RECORDS,'Capture record limit exceeded')
        input_records=index
        require(isinstance(entry,dict) and set(entry)=={'direction','hex'}
                and entry['direction'] in TYPES and isinstance(entry['hex'],str)
                and 0<len(entry['hex'])<=2*MAX_CHUNK
                and len(entry['hex'])%2==0 and re.fullmatch('[0-9a-fA-F]+',entry['hex']),
                f'Invalid capture record {index}')
        d=entry['direction']
        chunk=bytes.fromhex(entry['hex'])
        decoded_bytes+=len(chunk)
        require(decoded_bytes<=MAX_INPUT,'Decoded capture limit exceeded')
        for frame in streams[d].feed(chunk):
            frames+=1
            require(frames<=MAX_FRAMES,'Capture frame limit exceeded')
            r=classify(frame,d)
            correlation.feed(frame,d,frames)
            key=(d,r['route'],r['command_id'],r['name'],r['kind'],
                 r['evidence'],r['outbound_profile_allowed'])
            counts[key]+=1
            if 'state_observation' in r or r.get('state_decode_error'):
                states.append(dict(frame_index=frames,route=r['route'],
                                   observation=r.get('state_observation'),
                                   decode_error=r.get('state_decode_error',False)))
    require(input_records>0,'Empty capture')
    trailing={d:len(s.buffer) for d,s in streams.items()}
    entries=[dict(direction=k[0],route=k[1],command_id=k[2],name=k[3],kind=k[4],
                  evidence=k[5],outbound_profile_allowed=k[6],count=n)
             for k,n in counts.items()]
    return dict(scope='offline_capture_metadata',input_records=input_records,frames=frames,
                trailing_fragment_bytes=trailing,all_frames_complete=not any(trailing.values()),
                command_counts=entries,state_observations=states,
                diagnostic_correlation=correlation.report(not any(trailing.values())),
                unknown_frames=sum(n for k,n in counts.items() if k[3]=='unknown'),
                rejected_outbound_profiles=sum(n for k,n in counts.items() if k[6] is False),
                request_reply_pairing_verified=False,live_transaction_verified=False,
                recovery_verified=False,flash_allowed=False)


def load(path):
    path=Path(path)
    require(path.is_file() and path.stat().st_size<=MAX_INPUT,'Invalid capture file size')
    with path.open('rb') as f:
        raw=f.read(MAX_INPUT+1)
    require(0<len(raw)<=MAX_INPUT,'Invalid capture file size')
    report=analyze(json.loads(line) for line in raw.splitlines())
    return dict(report,capture_sha256=hashlib.sha256(raw).hexdigest())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture',type=Path)
    a=p.parse_args()
    try:
        report=load(a.capture)
        print(json.dumps(report,indent=2))
        return 0 if report['all_frames_complete'] else 1
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
