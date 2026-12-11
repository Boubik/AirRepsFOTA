"""Experimental read-only FOTA workspace status, from AB1562_UT 2020 DEX.

No erase, program, state change, lock, transaction or commit operations.
"""
import asyncio
from airreps.outbound_policy import send_readonly
import struct
import logging
from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require

START = 0x244000
LENGTH = 0x1bb000
SECTOR = 4096
COUNT = LENGTH // SECTOR
BITMAP_SIZE = (COUNT + 7)//8
RELAY_ACK = bytes.fromhex('055b0300010d00')
INNER_ID = b'\x33\x04'


def workspace_record(records):
    require(isinstance(records,list) and len(records)==2, 'Expected two partition records')
    candidates = [r for r in records if r.get('kind') == 0]
    require(len(candidates)==1, 'Expected exactly one FOTA candidate')
    r = candidates[0]
    require((r.get('selector'),r.get('unknown'),r.get('candidate_start'),r.get('candidate_length')) ==
            (255,0,START,LENGTH), 'Unexpected FOTA workspace layout; no query sent')
    other = next(r for r in records if r.get('kind') != 0)
    require((other.get('selector'),other.get('kind'),other.get('unknown'),other.get('candidate_start'),other.get('candidate_length')) ==
            (255,1,0,0x1a6000,0x9c000), 'Unexpected filesystem candidate layout')
    return r


def request(records, partner=False):
    workspace_record(records)
    payload = struct.pack('<BBBI',1,255,0,START)
    inner = b'\x05\x5a'+struct.pack('<H',len(payload)+2)+INNER_ID+payload
    return (b'\x05\x5a'+struct.pack('<H',len(inner)+4)+b'\x01\x0d\x05\x07'+inner) if partner else inner


def decode(frame):
    require(len(frame)>=20 and frame[:2]==b'\x05\x5d' and frame[4:6]==INNER_ID
            and len(frame)==4+int.from_bytes(frame[2:4],'little'), 'Unexpected erase-status reply')
    status,count,recipient,storage,start,length,n=struct.unpack_from('<BBBBIIH',frame,6)
    require(status==0 and count==1 and recipient==255 and storage==0, 'Erase-status status/recipient mismatch')
    require((start,length,n)==(START,LENGTH,BITMAP_SIZE) and len(frame)==20+n,
            'Erase-status address/length/bitmap mismatch')
    bitmap=frame[20:]
    # The 2020 SDK iterates MSB first and calls a set bit mIsErased.
    # This meaning is not independently verified on S505 hardware.
    ones=sum(bool(bitmap[i//8] & (0x80>>(i%8))) for i in range(COUNT))
    return dict(start=hex(start),length=length,sector_bytes=SECTOR,sectors=COUNT,
                bitmap_bytes=n,bitmap_set_bits=ones,bitmap_clear_bits=COUNT-ones,
                sdk2020_interpretation='set bit denotes erased sector',
                live_bitmap_semantics_verified=False,flash_allowed=False)


async def read_status(client, timeout, records, *, partner=False):
    command=request(records,partner)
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
        logging.debug('Workspace status RX chunk (%d B): %s',len(data),bytes(data).hex())
        try:
            for frame in assembler.feed(data):
                frames+=1
                logging.debug('Workspace status RX frame: %s',frame.hex())
                queue.put_nowait(frame)
        except ValueError as exc: queue.put_nowait(exc)
    async def receive():
        outer_ack=False
        inner_ack=False
        while True:
            frame=await queue.get()
            if isinstance(frame,Exception): raise frame
            if partner:
                if frame[4:6]!=b'\x01\x0d': continue
                if frame[1]==0x5b:
                    require(frame==RELAY_ACK and not outer_ack,'Workspace relay ACK rejected or duplicated')
                    outer_ack=True
                    continue
                require(outer_ack and frame[:2]==b'\x05\x5d' and frame[4:8]==b'\x01\x0d\x05\x07',
                        'Unexpected workspace relay envelope')
                frame=frame[8:]
                require(len(frame)>=6 and frame[0]==5 and len(frame)==4+int.from_bytes(frame[2:4],'little'),
                        'Malformed inner workspace response')
            elif frame[4:6]!=INNER_ID: continue
            require(frame[4:6]==INNER_ID,'Unexpected inner workspace command')
            if frame[1]==0x5b:
                require(frame==bytes.fromhex('055b0300330400') and not inner_ack,'Workspace inner ACK rejected or duplicated')
                inner_ack=True
                continue
            return decode(frame)
    route='Partner' if partner else 'Agent'
    phase='subscribe'
    logging.info('Workspace status %s: subscribe, query 0x0433 (timeout %.1fs)',route,timeout)
    try:
        await asyncio.wait_for(client.start_notify(rx,notify),timeout)
        try:
            require(client.is_connected,'Disconnected before workspace status')
            phase='GATT write acknowledgement'
            logging.debug('Workspace status TX: %s',command.hex())
            await asyncio.wait_for(send_readonly(client, tx, command),timeout)
            phase='RACE reply'
            logging.info('Workspace status %s: GATT write acknowledged; waiting for RACE reply',route)
            result=await asyncio.wait_for(receive(),timeout)
        except BaseException:
            if client.is_connected:
                try:
                    await asyncio.wait_for(client.stop_notify(rx),5)
                except Exception:
                    logging.warning('Workspace status notification cleanup failed; original error retained')
            raise
        else:
            phase='notification cleanup'
            if client.is_connected:
                await asyncio.wait_for(client.stop_notify(rx),5)
        require(client.is_connected,'Disconnected during workspace status')
    except TimeoutError as exc:
        raise TimeoutError(f'Workspace status {route}: {phase} timed out; chunks={chunks}, frames={frames}, connected={client.is_connected}') from exc
    logging.info('Workspace status %s: validated reply (%d frames)',route,frames)
    return result
