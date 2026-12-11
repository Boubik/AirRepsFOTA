"""Experimental legacy SHA256 query, limited to fixed S505 calibration and workspace windows.

Calibration uses already-backed-up bytes, read again via the verified storage
read command. No arbitrary ranges, firmware programming or state changes.
"""
import asyncio
from airreps.outbound_policy import send_readonly
import hashlib
import logging
from pathlib import Path
import struct

from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require
from airreps.range_backup import bind, check_block
from airreps.sector_backup import read_pass
from airreps.workspace_status import START, LENGTH, SECTOR, RELAY_ACK, workspace_record

CALIBRATION = 0x15000
HASH_ID = b'\x31\x04'
BLANK_SHA = hashlib.sha256(b'\xff'*SECTOR).hexdigest()
LARGE_SAMPLE = 4*SECTOR
WIDE_SAMPLE = 16*SECTOR
MAX_MAP_BATCH = 14
DEFAULT_MAP_BATCH = 10
WINDOWS = tuple(range(START,START+LENGTH-WIDE_SAMPLE+1,WIDE_SAMPLE)) + (START+LENGTH-WIDE_SAMPLE,)


def validate_range(address,length):
    require(type(address) is int and type(length) is int and
            ((address in (CALIBRATION,START) and length in (SECTOR,LARGE_SAMPLE,WIDE_SAMPLE))
             or (length==WIDE_SAMPLE and address in WINDOWS)),'Outside fixed hash samples')


def request(records, address, *, partner=False,length=SECTOR):
    workspace_record(records)
    validate_range(address,length)
    payload=struct.pack('<BBBII',1,255,0,address,length)
    inner=b'\x05\x5a'+struct.pack('<H',len(payload)+2)+HASH_ID+payload
    return b'\x05\x5a'+struct.pack('<H',len(inner)+4)+b'\x01\x0d\x05\x07'+inner if partner else inner


def decode(frame, address, *, length=SECTOR):
    validate_range(address,length)
    require(isinstance(frame,bytes) and len(frame)==50 and frame[:6]==bytes.fromhex('055d2e003104'),
            'Invalid hash response header or length')
    require(frame[6:10]==bytes((0,1,255,0)), 'Unexpected hash status/count/recipient/storage')
    require(struct.unpack_from('<II',frame,10)==(address,length),'Hash response range mismatch')
    return frame[18:].hex()


async def read_hash(client, timeout, records, address, *, partner=False,length=SECTOR):
    command=request(records,address,partner=partner,length=length)
    service=client.services.get_service(SERVICE)
    require(service is not None,'Missing RACE service')
    rx,tx=service.get_characteristic(RX),service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and 'write' in tx.properties,
            'Unexpected characteristics')
    queue,assembler=asyncio.Queue(),RaceFrames()
    chunks=frames=0
    def notify(_,data):
        nonlocal chunks,frames
        chunks+=1
        logging.debug('Workspace hash RX chunk (%d B): %s',len(data),bytes(data).hex())
        try:
            for frame in assembler.feed(data):
                frames+=1
                logging.debug('Workspace hash RX frame: %s',frame.hex())
                queue.put_nowait(frame)
        except ValueError as exc:
            queue.put_nowait(exc)
    async def receive():
        outer_ack=inner_ack=False
        while True:
            frame=await queue.get()
            if isinstance(frame,Exception):
                raise frame
            cid=frame[4:6]
            if cid not in (HASH_ID,b'\x01\x0d'):
                continue
            if partner:
                require(cid==b'\x01\x0d','Unexpected direct hash response')
                if frame[1]==0x5b:
                    require(frame==RELAY_ACK and not outer_ack,'Invalid or duplicate hash relay ACK')
                    outer_ack=True
                    continue
                require(outer_ack and frame[:2]==b'\x05\x5d' and frame[4:8]==b'\x01\x0d\x05\x07',
                        'Invalid hash relay envelope')
                frame=frame[8:]
                require(len(frame)>=6 and frame[0]==5 and len(frame)==4+int.from_bytes(frame[2:4],'little')
                        and frame[4:6]==HASH_ID,'Invalid inner hash response')
            else:
                require(cid==HASH_ID,'Unexpected relay hash response')
            if frame[1]==0x5b:
                require(frame==bytes.fromhex('055b0300310400') and not inner_ack,'Invalid or duplicate hash ACK')
                inner_ack=True
                continue
            return decode(frame,address,length=length)
    route='Partner' if partner else 'Agent'
    phase='subscribe'
    logging.info('Workspace hash %s: query 0x0431 at %#x, %d bytes (timeout %.1fs)',route,address,length,timeout)
    try:
        await asyncio.wait_for(client.start_notify(rx,notify),timeout)
        try:
            if not client.is_connected:
                raise ConnectionError('Disconnected before hash query')
            phase='GATT write acknowledgement'
            logging.debug('Workspace hash TX: %s',command.hex())
            await asyncio.wait_for(send_readonly(client, tx, command),timeout)
            phase='RACE reply'
            logging.info('Workspace hash %s at %#x: GATT write acknowledged; waiting for RACE reply',route,address)
            result=await asyncio.wait_for(receive(),timeout)
        except BaseException:
            if client.is_connected:
                try:
                    await asyncio.wait_for(client.stop_notify(rx),5)
                except Exception:
                    logging.warning('Hash notification cleanup failed; original error retained')
            raise
        else:
            if not client.is_connected:
                raise ConnectionError('Disconnected during hash query')
            phase='notification cleanup'
            await asyncio.wait_for(client.stop_notify(rx),5)
    except TimeoutError as exc:
        raise TimeoutError(f'Workspace hash {route} at {address:#x}: {phase} timed out; chunks={chunks}, frames={frames}, connected={client.is_connected}') from exc
    logging.info('Workspace hash %s at %#x: validated reply (%d frames)',route,address,frames)
    return result


async def sample(client, timeout, refs, initial, sides, root, *, length=SECTOR):
    """Validate hash semantics on known content before sampling workspace."""
    validate_range(CALIBRATION,length)
    manifest=check_block(Path(root)/f'{CALIBRATION:06x}',CALIBRATION,refs)
    expected_hashes=dict(manifest['sha256'])
    if length!=SECTOR:
        data={'left':bytearray(),'right':bytearray()}
        for address in range(CALIBRATION,CALIBRATION+length,SECTOR):
            block=Path(root)/f'{address:06x}'
            checked=check_block(block,address,refs)
            for side in data:
                raw=(block/f'{side}.bin').read_bytes()
                require(len(raw)==SECTOR and hashlib.sha256(raw).hexdigest()==checked['sha256'][side], 'Calibration checkpoint changed')
                data[side].extend(raw)
        expected_hashes={side:hashlib.sha256(raw).hexdigest() for side,raw in data.items()}
    blank_sha=hashlib.sha256(b'\xff'*length).hexdigest()
    hash_options={} if length==SECTOR else {'length':length}
    require(set(sides)=={'left','right'} and set(initial[0])==set(sides),'Expected both physical sides')
    for side in sides:
        workspace_record(sides[side]['candidate_partitions'])
    results={}
    logging.info('Hash experiment: 6 queries total, %d bytes each (calibration + two workspace samples per side), with identity checks',length)
    for i,side in enumerate(initial[0]):
        partner=bool(i)
        records=sides[side]['candidate_partitions']
        require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed before hash calibration')
        logging.info('Hash calibration: %s, backed-up range %#x',side,CALIBRATION)
        # The storage-read policy is unchanged: at most 16 KiB per pass,
        # with identity binding between passes in the larger calibration.
        pieces=[]
        for offset in range(0,length,LARGE_SAMPLE):
            stop=min(offset+LARGE_SAMPLE,length)
            if length> LARGE_SAMPLE:
                logging.info('  Calibration read %s: %d/%d bytes',side,stop,length)
            pieces.append(await read_pass(client,timeout,partner,
                          addresses=tuple(range(CALIBRATION+offset,CALIBRATION+stop,256)),
                          pilot=True,extended=True,chunk_pages=16,fast=True))
            if stop<length:
                require(await bind(client,timeout,refs,expected=initial)==initial,
                        'Identity changed between calibration reads')
        live=b''.join(pieces)
        expected=expected_hashes[side]
        require(hashlib.sha256(live).hexdigest()==expected,'Live calibration bytes differ from checkpoint')
        require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed after calibration read')
        logging.info('Hash %d/6: %s calibration SHA-256',3*i+1,side)
        digest=await read_hash(client,timeout,records,CALIBRATION,partner=partner,**hash_options)
        require(digest==expected,'Device hash differs from independently read sector')
        require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed after calibration hash')
        logging.info('Hash calibration passed: %s; sampling fixed workspace range twice',side)
        logging.info('Hash %d/6: %s workspace sample 1/2',3*i+2,side)
        first=await read_hash(client,timeout,records,START,partner=partner,**hash_options)
        require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed between hash samples')
        logging.info('Hash %d/6: %s workspace sample 2/2',3*i+3,side)
        second=await read_hash(client,timeout,records,START,partner=partner,**hash_options)
        require(first==second,'Workspace hash samples differ')
        logging.info('Hash %d/6: both samples match for %s; verifying identity',3*i+3,side)
        require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed after workspace hash')
        results[side]=dict(role='partner' if partner else 'agent',calibration_address=hex(CALIBRATION),
                           calibration_matches_checkpoint_and_live_read=True,
                           sampled_address=hex(START),sampled_length=length,
                           workspace_sha256=first,repeat_matches=True,matches_erased_digest=first==blank_sha)
    logging.info('Hash 6/6: both calibrations and repeated samples verified; final pair binding still required')
    return dict(sides=results,calibration_verified=True,route_binding_verified=False,
                workspace_independent_readback_verified=False,workspace_complete=False,
                resume_verified=False,flash_allowed=False)



async def scan_workspace(client, timeout, refs, initial, sides, calibration, *, progress_root=None, batch_limit=DEFAULT_MAP_BATCH):
    """Repeated bounded digest coverage, not an independent raw flash read."""
    require(set(sides)=={'left','right'} and set(initial[0])==set(sides),
            'Expected both physical sides')
    require(calibration.get('calibration_verified') is True and
            set(calibration.get('sides',{}))==set(sides),'Missing 64 KiB calibration')
    for i,side in enumerate(initial[0]):
        workspace_record(sides[side]['candidate_partitions'])
        row=calibration['sides'][side]
        require(row.get('sampled_length')==WIDE_SAMPLE and row.get('sampled_address')==hex(START)
                and row.get('role')==('partner' if i else 'agent')
                and row.get('calibration_matches_checkpoint_and_live_read') is True
                and row.get('repeat_matches') is True,'Invalid 64 KiB calibration evidence')
        digest=row.get('workspace_sha256')
        require(isinstance(digest,str) and len(digest)==64 and all(c in '0123456789abcdef' for c in digest),
                'Invalid calibration digest')
    if progress_root is not None:
        return await scan_batch(client,timeout,refs,initial,sides,calibration,progress_root,batch_limit)
    blank=hashlib.sha256(b'\xff'*WIDE_SAMPLE).hexdigest()
    results={}
    total=2*(len(WINDOWS)-1)
    completed=0
    logging.info('Workspace map: %d windows per side, %d additional repeated window pairs',len(WINDOWS),total)
    for i,side in enumerate(initial[0]):
        partner=bool(i)
        records=sides[side]['candidate_partitions']
        first=calibration['sides'][side]['workspace_sha256']
        rows=[dict(address=hex(START),length=WIDE_SAMPLE,sha256=first,repeat_matches=True,
                   matches_erased_digest=first==blank)]
        for address in WINDOWS[1:]:
            logging.info('Workspace map %d/%d: %s at %#x, two samples',completed+1,total,side,address)
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed before workspace window')
            first=await read_hash(client,timeout,records,address,partner=partner,length=WIDE_SAMPLE)
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed between workspace window samples')
            second=await read_hash(client,timeout,records,address,partner=partner,length=WIDE_SAMPLE)
            require(first==second,'Workspace window hash samples differ')
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed after workspace window')
            rows.append(dict(address=hex(address),length=WIDE_SAMPLE,sha256=first,repeat_matches=True,
                             matches_erased_digest=first==blank))
            completed+=1
            logging.info('Workspace map %d/%d verified (%s)',completed,total,'FF digest' if first==blank else 'non-FF digest')
        results[side]=dict(windows=rows,all_windows_match_erased_digest=all(r['matches_erased_digest'] for r in rows))
    return dict(sides=results,window_count_per_side=len(WINDOWS),window_length=WIDE_SAMPLE,
                covered_bytes_per_side=LENGTH,all_windows_repeat_match=True,
                all_windows_match_erased_digest=all(r['all_windows_match_erased_digest'] for r in results.values()),
                digest_coverage_complete=True,route_binding_verified=False,
                workspace_independent_readback_verified=False,atomic_snapshot_verified=False,
                resume_verified=False,flash_allowed=False)


async def scan_batch(client,timeout,refs,initial,sides,calibration,root,limit):
    from airreps.workspace_map_progress import MapProgress
    require(type(limit) is int and 1<=limit<=MAX_MAP_BATCH,'Invalid workspace batch limit')
    progress=MapProgress(root,refs,sides,WINDOWS,WIDE_SAMPLE)
    # Recheck both calibration anchors before appending any observation.
    for side in initial[0]:
        old=progress.get(side,START)
        require(old is None or old['sha256']==calibration['sides'][side]['workspace_sha256'],
                'Previously observed workspace digest changed; start a new map after review')
    for i,side in enumerate(initial[0]):
        progress.save(side,START,calibration['sides'][side]['workspace_sha256'],'partner' if i else 'agent')
    total=2*len(WINDOWS)
    logging.info('Workspace checkpoint: %d/%d historical windows; up to %d new windows this session',progress.count,total,limit)
    count=0
    # Interleave physical sides, resolving current roles anew every session.
    for address in WINDOWS[1:]:
        for i,side in enumerate(initial[0]):
            if progress.get(side,address) is not None: continue
            if count==limit: return progress.snapshot()
            partner=bool(i)
            records=sides[side]['candidate_partitions']
            logging.info('Workspace map %d/%d: %s at %#x, batch %d/%d',progress.count+1,total,side,address,count+1,limit)
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed before workspace window')
            first=await read_hash(client,timeout,records,address,partner=partner,length=WIDE_SAMPLE)
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed between workspace window samples')
            second=await read_hash(client,timeout,records,address,partner=partner,length=WIDE_SAMPLE)
            require(first==second,'Workspace window hash samples differ')
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed after workspace window')
            progress.save(side,address,first,'partner' if partner else 'agent')
            count+=1
            logging.info('Workspace map checkpoint saved: %d/%d',progress.count,total)
    return progress.snapshot()
