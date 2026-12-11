"""Experimental Classic RACE diagnostics for an explicitly selected paired device.

No automatic transport fallback, arbitrary frames, memory reads or firmware
writes. Channel selection is explicit: channel 21 is a lead from a different
Airoha model, not a verified S505 service. No physical reference binding.
"""
import argparse
import json
import re
import socket
import sys
import time

from airreps.airreps_fota import QUERIES,TWS_SEQUENCE,decode_query,require
from airreps.outbound_policy import validate
from airreps.race_capture import Stream
from airreps.guarded_backup import guard
from pathlib import Path

MAX_REPLY=65539
ACK=bytes.fromhex('055b0300010d00')


def query(transport,name,timeout):
    require(name in TWS_SEQUENCE,'Only exact TWS diagnostic queries allowed')
    raw=QUERIES[name]
    require(validate(raw)=='diagnostic','Outbound diagnostic policy rejected')
    parser=Stream('rx')
    partner=name.endswith('_partner')
    seen_ack=False
    result=None
    total=0
    deadline=time.monotonic()+timeout
    transport.send(raw,timeout)
    while result is None:
        remaining=deadline-time.monotonic()
        if remaining<=0:
            raise TimeoutError('RACE reply deadline')
        chunk=transport.receive(remaining)
        if not chunk:
            raise ConnectionError('Classic connection closed')
        total+=len(chunk)
        require(total<=MAX_REPLY,'Classic response exceeds bound')
        for frame in parser.feed(chunk):
            require(result is None,'Unexpected extra reply in same chunk')
            if partner and frame==ACK:
                require(not seen_ack,'Duplicate relay ACK')
                seen_ack=True
                continue
            if partner:
                require(seen_ack,'Missing relay ACK')
            result=decode_query(name,frame)
        if result is not None:
            require(not parser.buffer,'Trailing partial frame after reply')
    return result


def collect(transport,timeout,report):
    report.update(transport='classic_rfcomm_experimental',queries={},phase='build',
                  information_complete=False,physical_reference_binding_verified=False,
                  transport_equivalence_verified=False,flash_allowed=False)
    for name in TWS_SEQUENCE:
        report['phase']=name
        value=query(transport,name,timeout)
        if name=='identity_partner':
            require(value['side']!=report['queries']['identity']['side'],'Duplicate physical side')
        if name in ('version','version_partner'):
            require(value['version']=='31.6.505.23','Unexpected installed firmware')
        report['queries'][name]=value
    report.update(phase='complete',information_complete=True)
    return report


class SocketTransport:
    """Windows/Linux Bluetooth sockets, one connection attempt."""
    def __init__(self,address,channel,timeout):
        require(hasattr(socket,'AF_BLUETOOTH') and hasattr(socket,'BTPROTO_RFCOMM'),
                'Python Bluetooth RFCOMM socket support unavailable')
        self.sock=socket.socket(socket.AF_BLUETOOTH,socket.SOCK_STREAM,socket.BTPROTO_RFCOMM)
        try:
            self.sock.settimeout(timeout)
            self.sock.connect((address,channel))
        except BaseException:
            self.sock.close()
            raise

    def send(self,raw,timeout):
        require(raw in tuple(QUERIES[n] for n in TWS_SEQUENCE) and validate(raw)=='diagnostic',
                'Classic outbound policy rejected')
        self.sock.settimeout(timeout)
        self.sock.sendall(raw)

    def receive(self,timeout):
        self.sock.settimeout(timeout)
        return self.sock.recv(4096)

    def close(self):
        self.sock.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address',required=True,help='Explicit paired Classic Bluetooth MAC, not BLE UUID')
    p.add_argument('--channel',required=True,type=int,choices=range(1,31),metavar='1..30')
    p.add_argument('--timeout',type=float,default=15)
    p.add_argument('--out',type=Path,default=Path('backups/range-pilot-01'),
                   help='Existing shared advisory lock directory (macOS/Linux)')
    a=p.parse_args()
    report=dict(transport='classic_rfcomm_experimental',information_complete=False,flash_allowed=False)
    status=0
    try:
        require(re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}',a.address) is not None,
                'Expected explicit Classic MAC address')
        require(0<a.timeout<=60,'Invalid timeout')
        require(a.out.is_dir(),'Use existing backup directory')
        with guard(a.out):
            if sys.platform=='darwin':
                from airreps.classic_macos import MacTransport
                transport=MacTransport(a.address,a.channel,a.timeout)
            elif sys.platform.startswith('linux'):
                transport=SocketTransport(a.address,a.channel,a.timeout)
            else:
                raise ValueError('Classic probe requires macOS/Linux advisory lock support')
            try:
                collect(transport,a.timeout,report)
            finally:
                transport.close()
    except KeyboardInterrupt:
        status=130
        report['error']='Cancelled'
    except Exception as exc:
        status=1
        report['error']=f'{type(exc).__name__}: {exc}'
    if status:
        report['information_complete']=False
    print(json.dumps(report,indent=2))
    return status
