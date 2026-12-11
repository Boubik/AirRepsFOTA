#!/usr/bin/env python3
"""Read-only Airoha FOTA inspector and diagnostic BLE probe. No flash support."""
import argparse
import asyncio
from airreps.outbound_policy import send_readonly
from airreps.devices import bluetooth_unavailable,log_bluetooth_unavailable
from contextlib import suppress
import hashlib
import json
import lzma
import logging
import re
import struct
import sys
from pathlib import Path

LIMIT = 32 * 1024 * 1024
SERVICE = '5052494d-2dab-0341-6972-6f6861424c45'
RX = '43484152-2dab-3141-6972-6f6861424c45'
TX = '43484152-2dab-3241-6972-6f6861424c45'
BUILD_QUERY = bytes.fromhex('055a0200081e')
SDK_QUERY = bytes.fromhex('055a02000103')
PARTITION_QUERY = bytes.fromhex('055a0300001c00')
# Observed AB1562/S505 app trace (see README); no FOTA start/write/commit.
TWS_DIRECT = {
    'version': bytes.fromhex('055a0400071c01ff'),
    'identity': bytes.fromhex('055a0400091c01ff'),
    'tws_partition': bytes.fromhex('055a0700001c02ff00ff01'),
    'state': bytes.fromhex('055a0400041c01ff'),
}
def relay_query(command):
    # Only exact, previously observed read-only inner queries are permitted.
    if command not in TWS_DIRECT.values():
        raise ValueError('Unknown relay query')
    return b'\x05\x5a'+struct.pack('<H',len(command)+4)+b'\x01\x0d\x05\x07'+command

QUERIES = {'build': BUILD_QUERY, 'sdk': SDK_QUERY, 'partition': PARTITION_QUERY}
QUERIES.update(TWS_DIRECT)
QUERIES.update({name+'_partner':relay_query(cmd) for name,cmd in TWS_DIRECT.items()})
TWS_SEQUENCE = ('build','identity','identity_partner','version','version_partner','tws_partition','tws_partition_partner','state','state_partner')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def require(ok, message):
    if not ok:
        raise ValueError(message)

def inspect(path, *, with_image=False):
    path = Path(path)
    require(256 <= path.stat().st_size <= LIMIT, 'Unsupported file size')
    b = path.read_bytes()
    require(b[:32] == hashlib.sha256(b[256:]).digest(), 'Global SHA256 mismatch')
    require(b[32:256] == b'\xff' * 224, 'Unexpected header padding')
    pos, tlv = 256, {}
    while True:
        require(pos + 2 <= len(b), 'Missing TLV terminator')
        kind, = struct.unpack_from('<H', b, pos)
        pos += 2
        if kind == 0xffff:
            break
        require(pos + 2 <= len(b), 'Truncated TLV length')
        n, = struct.unpack_from('<H', b, pos)
        pos += 2
        require(pos+n <= len(b) and kind not in tlv, 'Invalid or repeated TLV')
        tlv[kind] = b[pos:pos+n]
        pos += n
        require(pos <= 65536, 'Unexpectedly large TLV header')
    require(set(tlv) == {0x11, 0x12, 0x13, 0x14}, 'Unsupported TLV layout')
    require(len(tlv[0x11]) == 10, 'Unexpected basic-info length')
    compression, integrity, offset, size = struct.unpack('<BBII', tlv[0x11])
    require((compression, integrity) == (1,1), 'Only LZMA + SHA256 supported')
    require(pos <= offset <= len(b) and offset+size == len(b), 'Payload bounds mismatch')
    require(b[pos:offset] == b'\xff' * (offset-pos), 'Unexpected payload padding')
    mover, checks = tlv[0x12], tlv[0x14]
    require(len(mover)>=4 and len(checks)>=4, 'Truncated section metadata')
    count, = struct.unpack_from('<I', mover)
    hashcount, = struct.unpack_from('<I', checks)
    require(0 < count <= 128 and count == hashcount and len(mover)==4+12*count and len(checks)==4+32*count, 'Invalid section counts')
    payload = b[offset:]
    d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=64*1024*1024)
    image = d.decompress(payload, max_length=LIMIT+1)
    require(len(image)<=LIMIT and d.eof and not d.unused_data, 'Incomplete or oversized LZMA stream')
    sections=[]
    expected = offset
    for i,(src,n,dest) in enumerate(struct.iter_unpack('<III', mover[4:])):
        start = src-offset
        require(src==expected and n>0 and 0<=start<start+n<=len(image), f'Section {i} source bounds')
        digest=sha(image[start:start+n])
        require(digest==checks[4+i*32:36+i*32].hex(), f'Section {i} SHA256 mismatch')
        require(dest+n<=2**32 and all(dest+n<=s['destination'] or dest>=s['destination']+s['size'] for s in sections), f'Section {i} destination overlap')
        sections.append(dict(index=i,source=src,destination=dest,size=n,sha256=digest))
        expected+=n
    require(expected-offset==len(image), 'Uncovered decompressed bytes')
    name = re.fullmatch(r'S505_cc ultra_AB1562AE_(V\d+(?:\.\d+){3})_(left|right)_FotaPackage\.bin',path.name,re.I)
    identity = parse_identity(image, sections)
    if name and identity:
        require(name[2].lower() == identity['side'], 'Filename and embedded side differ')
    report = dict(file=path.name,sha256=sha(b),global_sha256_ok=True,compressed_size=size,payload_offset=offset,decompressed_size=len(image),compression='LZMA',section_integrity='SHA256',header_version=tlv[0x13].split(b'\0',1)[0].decode('ascii','replace'),filename_version=name[1] if name else None,filename_side=name[2].lower() if name else None,sections=sections,embedded_identity=identity,flash_allowed=False)
    return (report, image) if with_image else report

def parse_identity(image, sections):
    if not sections or sections[0]['destination'] != 0x14000 or sections[0]['size'] != 4096:
        return None
    if image[0x809:0x816] != b'S505_cc ultra':
        return None
    tag = image[0x81d:0x82c]
    if tag not in (b'AB1562AE_ENC+_L', b'AB1562AE_ENC+_R'):
        return None
    return dict(model='S505_cc ultra', hardware='AB1562AE_ENC+', side='left' if tag[-1:] == b'L' else 'right', side_offset=0x82b, side_flash_address=0x1482b, metadata_hex=image[0x800:0x809].hex())

def pair(left,right):
    a,ai=inspect(left,with_image=True); b,bi=inspect(right,with_image=True)
    require(a['filename_side']=='left' and b['filename_side']=='right','Expected S505 left then right filename')
    require(a['filename_version']==b['filename_version'],'Filename versions differ')
    layout=lambda x: [(s['source'],s['size'],s['destination']) for s in x['sections']]
    require(layout(a)==layout(b),'Section layouts differ')
    require(a['sha256']!=b['sha256'],'Both packages identical; investigate side mapping')
    require(a['embedded_identity'] and b['embedded_identity'], 'Unknown embedded device identity')
    require(a['embedded_identity']['side']=='left' and b['embedded_identity']['side']=='right', 'Unexpected embedded sides')
    differences=[i for i,(x,y) in enumerate(zip(ai,bi)) if x!=y]
    require(differences == [0x82b], 'Unexpected L/R payload differences; manual review needed')
    return dict(left=a,right=b,side_difference_offsets=differences,matching_sections=[i for i,(x,y) in enumerate(zip(a['sections'],b['sections'])) if x['sha256']==y['sha256']],compatibility_verified=False,flash_allowed=False,reason='File integrity only. Filename identity, upgrade path, TWS protocol and recovery not authenticated.')

def decode_build(packet):
    if len(packet)<6 or packet[:2]!=b'\x05\x5b' or packet[4:6]!=b'\x08\x1e':
        return None
    require(len(packet)==4+int.from_bytes(packet[2:4],'little'),'Truncated or malformed RACE reply')
    return [x.decode('ascii') for x in re.findall(rb'[ -~]{4,}',packet[6:])]

class RaceFrames:
    """Assemble complete incoming RACE frames; never transmit data."""
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        frames = []
        while len(self.buffer) >= 4:
            require(self.buffer[0] == 5 and self.buffer[1] in (0x5b, 0x5d), 'Unexpected RACE frame header')
            size = int.from_bytes(self.buffer[2:4], 'little') + 4
            require(6 <= size <= 65539, 'Invalid RACE frame size')
            if len(self.buffer) < size:
                break
            frames.append(bytes(self.buffer[:size]))
            del self.buffer[:size]
        return frames

def compare(left_old, right_old, left_new, right_new):
    old=pair(left_old,right_old); new=pair(left_new,right_new)
    changes=[]
    for side in ('left','right'):
        x,y=old[side],new[side]
        before={v['destination']:v for v in x['sections']}
        after={v['destination']:v for v in y['sections']}
        for addr in sorted(before.keys()|after.keys()):
            b,c=before.get(addr),after.get(addr)
            changes.append(dict(side=side,address=addr,old_size=b['size'] if b else None,new_size=c['size'] if c else None,identical=bool(b and c and b['sha256']==c['sha256'])))
    return dict(old=old,new=new,sections=changes,compatibility_verified=False,flash_allowed=False)


def decode_query(name, frame):
    command=QUERIES[name]
    if name.removesuffix('_partner') in TWS_DIRECT:
        return decode_tws(name,frame)
    require(len(frame)>=6 and frame[0]==5 and frame[1] in ((0x5b,0x5d) if name=='partition' else (0x5b,)) and frame[4:6]==command[4:6], 'Wrong RACE response')
    require(len(frame)==4+int.from_bytes(frame[2:4],'little'), 'Invalid response length')
    result=dict(hex=frame.hex(),length=len(frame))
    if name=='build':
        result['strings']=decode_build(frame)
        require(any('AB1562E_SDK' in x for x in result['strings']), 'Unexpected SDK build; stop')
    elif name=='sdk':
        result['strings']=[x.decode('ascii') for x in re.findall(rb'[ -~]{4,}',frame[6:])]
    elif name=='partition':
        payload=frame[6:]
        if frame[1]==0x5d or len(payload)!=11:
            result['status']='unknown response layout'
            return result
        status, reserved, address, length=struct.unpack('<BHII',payload)
        result.update(return_code=status,unknown_field=reserved)
        if status==0 and length>0 and address+length<=2**32:
            result.update(candidate_start=address,candidate_length=length,status='candidate staging partition, role unknown')
        else:
            result['status']='unusable partition response'
    return result


def decode_tws(name, frame):
    partner=name.endswith('_partner')
    key=name.removesuffix('_partner')
    require(len(frame)>=6 and frame[:2]==b'\x05\x5d' and len(frame)==4+int.from_bytes(frame[2:4],'little'),'Invalid TWS notification')
    outer=frame
    if partner:
        require(frame[4:8]==b'\x01\x0d\x05\x07','Unexpected relay envelope')
        frame=frame[8:]
    require(len(frame)>=8 and frame[:2]==b'\x05\x5d' and frame[4:6]==TWS_DIRECT[key][4:6] and len(frame)==4+int.from_bytes(frame[2:4],'little'),'Invalid inner TWS notification')
    payload=frame[6:]
    require(payload[0]==0,f'TWS query returned nonzero status: 0x{payload[0]:02x}')
    r=dict(hex=outer.hex(),inner_hex=frame.hex(),role='partner' if partner else 'agent',return_code=payload[0])
    if key=='identity':
        require(payload[1:3]==b'\x01\xff','Unexpected identity selector')
        fields=payload[3:]
        require(len(fields)==50,'Unexpected identity length')
        require(fields[10:30].rstrip(b'\0')==b'S505_cc ultra','Unexpected model identity')
        tag=fields[30:].rstrip(b'\0')
        require(tag in (b'AB1562AE_ENC+_L',b'AB1562AE_ENC+_R'),'Unexpected hardware identity')
        r.update(model='S505_cc ultra',hardware='AB1562AE_ENC+',side='left' if tag.endswith(b'L') else 'right',metadata_hex=fields[:10].hex())
    elif key=='version':
        require(len(payload)>=4 and payload[1:3]==b'\x01\xff' and payload[3]==len(payload)-4,'Unexpected version layout')
        version=payload[4:].decode('ascii','strict')
        require(re.fullmatch(r'V?\d+(?:\.\d+){3}',version) is not None,'Unexpected version string')
        r['version']=version
    elif key=='tws_partition':
        require(len(payload)==24 and payload[1]==2,'Unknown TWS partition response layout')
        records=[]
        for selector,kind,unknown,start,length in struct.iter_unpack('<BBBII',payload[2:]):
            require(selector==255 and length>0 and start+length<=2**32,'Invalid partition record')
            records.append(dict(selector=selector,kind=kind,unknown=unknown,candidate_start=start,candidate_length=length))
        require({x['kind'] for x in records}=={0,1},'Unexpected partition kinds')
        r.update(records=records,status='Candidate records only; meanings and device flash bounds unverified')
    elif key=='state':
        require(len(payload)==5 and payload[1:3]==b'\x01\xff','Unknown TWS state layout')
        r['state_hex']=payload[3:].hex()
    return r


class RelayRejectedFF(ValueError):
    """Exact observed relay NACK; underlying device reason is unknown."""


def matches_query(name,frame):
    cmd=QUERIES[name]
    if frame[4:6]!=cmd[4:6]: return False
    if name.endswith('_partner'):
        # Relay acknowledgement is not the inner reply. A nonzero ACK is fatal.
        if frame[1]==0x5b:
            if frame == bytes.fromhex('055b0300010dff'):
                raise RelayRejectedFF('Relay acknowledgement rejected: 0xff')
            require(frame[6:]==b'\0', f'Relay acknowledgement rejected or malformed (payload length={len(frame)-6}, status={frame[6]:#04x})' if len(frame)>6 else 'Empty relay acknowledgement')
            return False
        require(frame[1]==0x5d and frame[6:8]==b'\x05\x07' and len(frame)>=14,'Unexpected relay notification')
        return frame[12:14]==TWS_DIRECT[name.removesuffix('_partner')][4:6]
    return frame[1] in ((0x5d,) if name in TWS_DIRECT else (0x5b,0x5d) if name=='partition' else (0x5b,))


async def session(client, names, reply_timeout):
    log=logging.getLogger('airreps')
    service=client.services.get_service(SERVICE)
    require(service is not None,'Missing expected RACE service')
    rx=service.get_characteristic(RX); tx=service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and 'write' in tx.properties,'Unexpected characteristics')
    queue=asyncio.Queue(maxsize=64)
    assembler=RaceFrames()
    receive_fault=None
    def notify(_,data):
        nonlocal receive_fault
        if receive_fault is not None or not data:
            return  # empty chunks contain no protocol evidence
        try:
            require(len(data)<=65539,'Invalid diagnostic notification size')
            log.debug('RX notification %d B: %s',len(data),bytes(data).hex())
            for frame in assembler.feed(data):
                queue.put_nowait(frame)
        except (ValueError,asyncio.QueueFull) as exc:
            receive_fault=ValueError('Invalid or overflowing diagnostic receive stream: '+str(exc))
            # Wake a receiver blocked on an empty queue without waiting for its deadline.
            if queue.empty():
                queue.put_nowait(None)
    def background_battery(frame):
        # The retained diagnostic replay includes this exact unsolicited
        # role-0 notification profile. Never discard arbitrary other frames.
        return (len(frame)==9 and frame[:8]==bytes.fromhex('055d0500d60c0000')
                and frame[8]<=100)
    def check_boundary():
        if receive_fault is not None:
            raise receive_fault
        require(not assembler.buffer,'Partial RACE frame at diagnostic boundary')
        while not queue.empty():
            require(background_battery(queue.get_nowait()),'Unexpected queued diagnostic response')
    log.info('Subscribing to RACE notifications')
    await asyncio.wait_for(client.start_notify(rx,notify),timeout=reply_timeout)
    results={}
    try:
        for name in names:
            command=QUERIES[name] # fixed read-only allowlist, no arbitrary packets
            if not client.is_connected: raise ConnectionError(f'Disconnected before diagnostic {name}')
            log.info('Sending %s diagnostic query (timeout %.1fs)',name,reply_timeout)
            log.debug('TX %s: %s',name,command.hex())
            try:
                check_boundary()
                async def exchange():
                    # One shared write-and-receive budget, rather than two sequential timeouts.
                    await send_readonly(client, tx, command)
                    relay_ack=False
                    while True:
                        if receive_fault is not None:
                            raise receive_fault
                        frame=await queue.get()
                        if receive_fault is not None:
                            raise receive_fault
                        if background_battery(frame):
                            continue
                        if name.endswith('_partner') and frame[4:6]==bytes.fromhex('010d') and frame[1]==0x5b:
                            require(not relay_ack,'Duplicate relay acknowledgement')
                            matches_query(name,frame)  # validates success or exact observed NACK
                            relay_ack=True
                            continue
                        require(matches_query(name,frame),'Unexpected diagnostic response')
                        require(not name.endswith('_partner') or relay_ack,'Missing relay acknowledgement')
                        result=decode_query(name,frame)
                        check_boundary()
                        return result
                results[name]=await asyncio.wait_for(exchange(),timeout=reply_timeout)
                log.info('Received and decoded %s diagnostic reply',name)
                if name=='identity_partner':
                    require(results['identity']['side'] != results[name]['side'],'Agent and partner report same side')
            except (TimeoutError,ValueError) as exc:
                log.warning('Diagnostic %s failed: %s: %s', name, type(exc).__name__, str(exc) or 'no reply before deadline')
                if name=='build': raise RuntimeError(f'Build reply failed: {type(exc).__name__}: {exc}') from exc
                results[name]={'error':f'{type(exc).__name__}: {exc}'}
                if isinstance(exc, RelayRejectedFF):
                    log.info('Partner relay rejected; keep both buds awake, case open and audio connected; no further queries in this session')
                    # Retry is allowed only for a clean, unambiguous NACK.
                    try:
                        check_boundary()
                    except ValueError as boundary_error:
                        results[name]['error'] += '; '+str(boundary_error)
                    else:
                        results[name]['relay_rejected_ff'] = True
                break  # no more commands after an ambiguous response
    finally:
        # Never replace an exception already propagating (including cancellation).
        propagating = sys.exc_info()[0] is not None
        cleanup_error = None
        if client.is_connected:
            try:
                await asyncio.wait_for(client.stop_notify(rx), timeout=5)
            except Exception:
                cleanup_error = 'notification cleanup failed; stop'
            if cleanup_error is None and not client.is_connected:
                cleanup_error = 'disconnected during notification cleanup; stop'
        else:
            cleanup_error = 'disconnected before notification cleanup; stop'
        if cleanup_error is None and not propagating:
            errors = [result for result in results.values() if 'error' in result]
            if not errors or any(result.get('relay_rejected_ff') is True for result in errors):
                try:
                    check_boundary()
                except ValueError as exc:
                    cleanup_error = 'ambiguous receive stream during notification cleanup: '+str(exc)
        if cleanup_error is not None:
            errors = [result for result in results.values() if 'error' in result]
            for result in errors:
                result.pop('relay_rejected_ff', None)
                result['error'] += '; ' + cleanup_error
            log.warning('Diagnostic %s',cleanup_error)
            if not propagating and not errors:
                # A successful-looking result must not permit reuse of this link.
                # ValueError is deliberately non-recoverable in guarded_backup.
                raise ValueError(cleanup_error)
    return results


def complete_probe(queries, names):
    return (isinstance(queries,dict) and set(queries)==set(names) and
            all(isinstance(value,dict) and 'error' not in value for value in queries.values()))


async def probe(address, scan_timeout=5, connect_timeout=30, reply_timeout=20, attempts=3, inventory=False, tws=False):
    from bleak import BleakClient, BleakScanner
    log=logging.getLogger('airreps')
    for attempt in range(attempts):
        stage='scan'; connected=False
        try:
            log.info('Attempt %d/%d: scanning %.1fs; keep both buds in open case',attempt+1,attempts,scan_timeout)
            devices=await BleakScanner.discover(timeout=scan_timeout)
            device=next((d for d in devices if d.address.casefold()==address.casefold()),None)
            require(device is not None,'Target UUID not found; keep audio connected to macOS')
            log.info('Found %s (%s)',device.name,device.address)
            stage='connect / GATT discovery'
            # Alternate full and UUID-scoped discovery. Never retry after a command was sent.
            kwargs={'services':[SERVICE]} if attempt%2 else {}
            log.info('Connecting; discovery mode=%s, timeout %.1fs', 'RACE only' if kwargs else 'full',connect_timeout)
            async with BleakClient(device,timeout=connect_timeout,**kwargs) as client:
                connected=True
                log.info('GATT ready')
                stage='diagnostic queries'
                names=TWS_SEQUENCE if tws else ('build','sdk','partition') if inventory else ('build',)
                result=await session(client,names,reply_timeout)
            return dict(queries=result,probe_complete=complete_probe(result,names),flash_allowed=False,physical_roles_verified=False,reported_sides_distinct=bool('identity' in result and 'identity_partner' in result and result['identity'].get('side') and result['identity_partner'].get('side') and result['identity']['side']!=result['identity_partner']['side']))
        except Exception as exc:
            if bluetooth_unavailable(exc):
                log_bluetooth_unavailable(exc)
                raise
            log.warning('%s failed: %s: %s',stage,type(exc).__name__,exc)
            if connected or attempt+1==attempts:
                raise RuntimeError(f'{stage}: {type(exc).__name__}: {exc}') from exc
            await asyncio.sleep(2)
    raise RuntimeError('Unreachable')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('inspect').add_argument('file',type=Path)
    pp=sub.add_parser('pair'); pp.add_argument('left',type=Path); pp.add_argument('right',type=Path)
    cp=sub.add_parser('compare'); cp.add_argument('old_left',type=Path); cp.add_argument('old_right',type=Path); cp.add_argument('new_left',type=Path); cp.add_argument('new_right',type=Path)
    probe_parser=sub.add_parser('probe')
    probe_parser.add_argument('--address',required=True)
    probe_parser.add_argument('--scan-timeout',type=float,default=5)
    probe_parser.add_argument('--connect-timeout',type=float,default=30)
    probe_parser.add_argument('--reply-timeout',type=float,default=20)
    probe_parser.add_argument('--attempts',type=int,default=3)
    group=probe_parser.add_mutually_exclusive_group()
    group.add_argument('--inventory',action='store_true',help='Legacy diagnostic queries')
    group.add_argument('--tws',action='store_true',help='Experimental read-only TWS queries, based on public same-model SPP trace')
    probe_parser.add_argument('--debug','--verbose',action='store_true',help='Detailed BLE and raw packet logging')
    a=p.parse_args()
    logging.basicConfig(level=logging.DEBUG if getattr(a,'debug',False) else logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    try:
        if a.cmd=='probe': require(all(0 < t <= 120 for t in (a.scan_timeout,a.connect_timeout,a.reply_timeout)), 'Timeouts must be within (0, 120] seconds')
        if a.cmd=='inspect': r=inspect(a.file)
        elif a.cmd=='pair': r=pair(a.left,a.right)
        elif a.cmd=='compare': r=compare(a.old_left,a.old_right,a.new_left,a.new_right)
        else:
            require(1<=a.attempts<=5,'Attempts must be 1..5')
            r=asyncio.run(probe(a.address,a.scan_timeout,a.connect_timeout,a.reply_timeout,a.attempts,a.inventory,a.tws))
        print(json.dumps(r,indent=2))
        if a.cmd=='probe' and r.get('probe_complete') is not True:
            print('ERROR: Incomplete diagnostic probe; retain the report and stop',file=sys.stderr)
            return 1
    except (ValueError,OSError,ImportError,lzma.LZMAError,RuntimeError) as e:
        print(f'ERROR: {type(e).__name__}: {e}',file=sys.stderr); return 1
    return 0
if __name__=='__main__': sys.exit(main())
