"""Find candidate RACE ATT handles in a retained Android log or bugreport ZIP.

No capture generation, Bluetooth access, extraction to disk or packet replay.
UUID declaration matches and recognizable packet headers are distinct evidence.
Cached discovery, filtered logs and capture gaps can prevent identification.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import sys
import uuid
import zipfile

from airreps.airreps_fota import QUERIES,require
from airreps.btsnoop_import import att_events,MAX_FILE
from airreps.race_capture import header

UUIDS={
    'tx':uuid.UUID('43484152-2dab-3241-6972-6f6861424c45').bytes[::-1],
    'rx':uuid.UUID('43484152-2dab-3141-6972-6f6861424c45').bytes[::-1],
}


def survey(raw):
    groups=defaultdict(lambda:dict(declarations={'tx':set(),'rx':set()},
                                  recognizable={'tx':Counter(),'rx':Counter()},
                                  values={'tx':Counter(),'rx':Counter()}))
    pending={}
    epochs=defaultdict(set)
    for connection,epoch,direction,att in att_events(raw):
        key=(connection,epoch)
        epochs[connection].add(epoch)
        g=groups[key]
        op=att[0]
        if direction=='tx' and op in (0x08,0x04,0x06,0x10):
            pending[key]=(op==0x08 and len(att)==7 and att[5:]==b'\x03\x28')
        elif direction=='rx' and op in (0x01,0x05,0x07,0x09,0x11):
            declaration=pending.pop(key,False)
            if declaration and op==0x09 and len(att)>=23 and att[1]==21 and (len(att)-2)%21==0:
                for i in range(2,len(att),21):
                    value_handle=int.from_bytes(att[i+3:i+5],'little')
                    if value_handle:
                        for role,u in UUIDS.items():
                            if att[i+5:i+21]==u:
                                g['declarations'][role].add(value_handle)
        if op not in (0x12,0x52,0x1b,0x1d) or len(att)<4:
            continue
        if (direction=='tx')!=(op in (0x12,0x52)):
            continue
        attr=int.from_bytes(att[1:3],'little')
        value=att[3:]
        if not attr:
            continue
        g['values'][direction][attr]+=1
        # Recognize only complete RACE frames. Exact known diagnostic TX is
        # stronger than a header; neither proves a characteristic UUID.
        try:
            cid=header(value,direction)
        except ValueError:
            continue
        if direction=='tx' and value in QUERIES.values():
            g['recognizable'][direction][attr]+=1
        elif cid in (0x0d01,0x0402,0x0403,0x0404,0x0431,0x0433,0x1c00,
                     0x1c01,0x1c02,0x1c04,0x1c05,0x1c06,0x1c07,0x1c08,0x1c09,0x1c0a,0x1e08):
            g['recognizable'][direction][attr]+=1
    candidates=[]
    for (connection,epoch),g in sorted(groups.items()):
        if not any(g['declarations'].values()) and not all(g['recognizable'].values()):
            continue
        tx=g['declarations']['tx'] or set(g['recognizable']['tx'])
        rx=g['declarations']['rx'] or set(g['recognizable']['rx'])
        for t in sorted(tx):
            for r in sorted(rx):
                if t==r or not g['values']['tx'][t] or not g['values']['rx'][r]:
                    continue
                candidates.append(dict(connection=hex(connection),epoch=epoch,tx_handle=hex(t),rx_handle=hex(r),
                    tx_value_chunks=g['values']['tx'][t],rx_value_chunks=g['values']['rx'][r],
                    tx_recognizable_frames=g['recognizable']['tx'][t],rx_recognizable_frames=g['recognizable']['rx'][r],
                    both_characteristic_uuid_declarations_observed=t in g['declarations']['tx'] and r in g['declarations']['rx'],
                    single_observed_att_epoch=len(epochs[connection])==1))
                require(len(candidates)<=4096,'Too many candidate handle pairs')
    return dict(capture_sha256=hashlib.sha256(raw).hexdigest(),candidates=candidates,
                automatic_selection=False,physical_agent_side_verified=False,flash_allowed=False)


def inspect(path):
    path=Path(path)
    reports=[]
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            entries=[e for e in z.infolist() if not e.is_dir() and
                     e.filename.rsplit('/',1)[-1] in ('btsnoop_hci.log','btsnoop_hci.log.last','btsnoop_hci.log.bak')]
            require(0<len(entries)<=8,'No supported btsnoop logs or too many in ZIP')
            require(sum(e.file_size for e in entries)<=2*MAX_FILE,'Combined snoop logs too large')
            for e in entries:
                require(0<e.file_size<=MAX_FILE,'Invalid snoop member size')
                with z.open(e) as f:
                    raw=f.read(MAX_FILE+1)
                try:
                    reports.append(dict(member=e.filename,**survey(raw)))
                except ValueError as exc:
                    reports.append(dict(member=e.filename,error=str(exc),candidates=[]))
    else:
        with path.open('rb') as f:
            raw=f.read(MAX_FILE+1)
        require(0<len(raw)<=MAX_FILE,'Invalid snoop file size')
        reports.append(survey(raw))
    return dict(scope='offline_capture_handle_candidates',logs=reports,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture',type=Path,help='Existing btsnoop log or Android bugreport ZIP')
    a=p.parse_args()
    try:
        r=inspect(a.capture)
        print(json.dumps(r,indent=2))
        return 0 if any(x['candidates'] for x in r['logs']) else 1
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
