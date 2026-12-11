"""Import standard Android btsnoop HCI UART logs (datalink 1002).

Only explicitly selected ACL connection and ATT characteristic handles are
analyzed. Handles are not discovered or guessed. Reject loss/truncation and
ambiguous fragments instead of resynchronizing. No Bluetooth access.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from airreps.airreps_fota import require
from airreps.race_capture import analyze, MAX_INPUT

MAX_FILE=64*1024*1024
MAX_PACKETS=500000


def att_events(raw, connection=None):
    """Yield complete ATT PDUs with ACL handle, connection epoch and direction."""
    require(len(raw)>=16 and raw[:8]==b'btsnoop\0' and
            struct.unpack_from('>II',raw,8)==(1,1002),'Expected HCI UART btsnoop v1 (1002)')
    require(connection is None or type(connection) is int and 0<=connection<=0xeff,'Invalid ACL connection')
    pos=16
    fragments={}
    epochs={}
    seen=set()
    count=0
    while pos<len(raw):
        require(pos+24<=len(raw),'Truncated btsnoop record header')
        original,included,flags,lost,_=struct.unpack_from('>IIIIQ',raw,pos)
        pos+=24
        count+=1
        require(count<=MAX_PACKETS and original==included and 0<included<=65540
                and pos+included<=len(raw),'Truncated or oversized HCI packet')
        require(lost==0 and flags in (0,1,2,3),'Capture loss or unsupported flags')
        packet=raw[pos:pos+included]
        pos+=included
        # Connection lifecycle events can make an ACL handle ambiguous. Reject
        # selected-handle disconnection after selected traffic has started.
        if packet[0]==4:
            require(len(packet)>=3 and len(packet)==3+packet[2],'Malformed HCI event')
            if packet[1]==5 and len(packet)==7 and packet[3]==0:
                h=int.from_bytes(packet[4:6],'little')
                if connection is None or h==connection:
                    require(not any(k[0]==h for k in fragments),'Selected connection ended with incomplete ACL fragment')
                    if h in seen:
                        epochs[h]=epochs.get(h,0)+1
            continue
        if packet[0]!=2:
            continue
        require(flags in (0,1) and len(packet)>=5,'Invalid ACL packet flags/header')
        handle,length=struct.unpack_from('<HH',packet,1)
        require(len(packet)==5+length,'ACL length mismatch')
        h=handle&0xfff
        if connection is not None and h!=connection:
            continue
        seen.add(h)
        epoch=epochs.get(h,0)
        require(handle>>14==0,'Broadcast ACL not supported')
        direction='rx' if flags&1 else 'tx'
        key=(h,direction)
        pb=(handle>>12)&3
        payload=packet[5:]
        if pb in (0,2):
            require(key not in fragments and len(payload)>=4,'Overlapping or truncated L2CAP start')
            size,cid=struct.unpack_from('<HH',payload)
            total=size+4
            require(len(payload)<=total,'L2CAP length mismatch')
            fragments[key]=(total,cid,bytearray(payload))
        elif pb==1:
            require(key in fragments,'Orphan ACL continuation')
            total,cid,buffer=fragments[key]
            require(len(buffer)+len(payload)<=total,'L2CAP continuation exceeds length')
            buffer.extend(payload)
        else:
            raise ValueError('Unsupported ACL packet boundary flag')
        total,cid,buffer=fragments[key]
        if len(buffer)!=total:
            continue
        del fragments[key]
        if cid!=4:
            continue
        att=buffer[4:]
        require(att,'Empty ATT PDU')
        yield h,epoch,direction,bytes(att)
    require(not fragments,'Incomplete selected ACL fragment at EOF')


def records(raw, connection, tx_handle, rx_handle):
    require(type(connection) is int and 0<=connection<=0xeff and
            all(type(h) is int and 1<=h<=0xffff for h in (tx_handle,rx_handle))
            and tx_handle!=rx_handle,'Explicit distinct ATT handles required')
    selected_epoch=None
    decoded=0
    for h,epoch,direction,att in att_events(raw,connection):
        if selected_epoch is not None:
            require(epoch==selected_epoch,'Selected ACL handle reused after disconnection; isolate one connection epoch')
        opcode=att[0]
        if opcode not in (0x12,0x52,0x1b,0x1d):
            continue
        require(len(att)>=3,'Truncated ATT value header')
        attr=int.from_bytes(att[1:3],'little')
        if attr not in (tx_handle,rx_handle):
            continue
        require((direction=='tx' and attr==tx_handle and opcode in (0x12,0x52))
                or (direction=='rx' and attr==rx_handle and opcode in (0x1b,0x1d)),
                'Unexpected ATT direction or opcode on selected characteristic')
        require(len(att)>3,'Empty selected ATT value')
        selected_epoch=epoch
        value=att[3:]
        decoded+=len(value)
        require(decoded<=MAX_INPUT,'Selected RACE payload limit exceeded')
        yield dict(direction=direction,hex=value.hex())


def inspect(path,connection,tx_handle,rx_handle):
    with Path(path).open('rb') as f:
        raw=f.read(MAX_FILE+1)
    require(0<len(raw)<=MAX_FILE,'Invalid btsnoop size')
    result=analyze(records(raw,connection,tx_handle,rx_handle))
    return dict(result,source='btsnoop_hci_uart',capture_sha256=hashlib.sha256(raw).hexdigest(),
                selected_connection=connection,selected_tx_handle=tx_handle,selected_rx_handle=rx_handle,
                characteristic_uuid_mapping_verified=False,connection_epoch_verified=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture',type=Path)
    for name in ('connection','tx-handle','rx-handle'):
        p.add_argument('--'+name,required=True,type=lambda s:int(s,0))
    a=p.parse_args()
    try:
        r=inspect(a.capture,a.connection,a.tx_handle,a.rx_handle)
        print(json.dumps(r,indent=2))
        return 0 if r['all_frames_complete'] else 1
    except (OSError,ValueError,TypeError,KeyError,struct.error) as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
