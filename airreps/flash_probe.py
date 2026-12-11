#!/usr/bin/env python3
"""Experimental fixed-page flash read; no erase, program, or update commands."""
import argparse
import asyncio
from airreps.outbound_policy import send_readonly
from airreps.devices import bluetooth_unavailable,log_bluetooth_unavailable
from contextlib import suppress
import hashlib
import json
import logging
import struct
import sys

from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require, session

ADDRESS = 0x14800
PAGE_SIZE = 256
# Storage type 0, one 256-byte page, little-endian address (RACE 0x0403).
READ_REQUEST = struct.pack('<BBHHBBI', 5, 0x5a, 8, 0x0403, 0, 1, ADDRESS)
IDENTITY_QUERIES = ('build', 'identity', 'identity_partner')


def decode_page(frame):
    require(len(frame) >= 6 and frame[:2] == b'\x05\x5b' and
            frame[4:6] == b'\x03\x04', 'Unexpected flash response type')
    require(len(frame) == 4 + int.from_bytes(frame[2:4], 'little'),
            'Invalid flash response length')
    require(len(frame) >= 7 and frame[6] == 0, 'Flash read rejected')
    require(len(frame) == 14 + PAGE_SIZE, 'Unexpected flash page size')
    status, storage, _, _, address = struct.unpack_from('<BBBBI', frame, 6)
    require(storage == 0 and address == ADDRESS, 'Flash response address/storage mismatch')
    return frame[14:]


def identity_page(page, side):
    require(len(page) == PAGE_SIZE, 'Invalid page size')
    require(side in ('left', 'right'), 'Unknown side')
    require(page[9:22] == b'S505_cc ultra', 'Flash model marker differs')
    expected = b'AB1562AE_ENC+_' + (b'L' if side == 'left' else b'R')
    require(page[0x1d:0x2c] == expected, 'Flash hardware/side marker differs')


def checked_identity(results):
    require(set(results) == set(IDENTITY_QUERIES) and
            not any('error' in r for r in results.values()), 'Incomplete identity diagnostics')
    a, b = results['identity']['side'], results['identity_partner']['side']
    require({a, b} == {'left', 'right'}, 'Distinct sides required')
    return a, b


async def read_page(client, timeout):
    service = client.services.get_service(SERVICE)
    require(service is not None, 'Missing RACE service')
    rx, tx = service.get_characteristic(RX), service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and
            'write' in tx.properties, 'Unexpected characteristics')
    queue = asyncio.Queue()
    assembler = RaceFrames()

    def notify(_, data):
        try:
            for frame in assembler.feed(data):
                queue.put_nowait(frame)
        except ValueError as exc:
            queue.put_nowait(exc)

    await asyncio.wait_for(client.start_notify(rx, notify), timeout)
    try:
        require(client.is_connected, 'Disconnected before read')
        await asyncio.wait_for(send_readonly(client, tx, READ_REQUEST), timeout)

        async def receive():
            while True:
                frame = await queue.get()
                if isinstance(frame, Exception):
                    raise frame
                if frame[4:6] == b'\x03\x04':
                    return decode_page(frame)

        return await asyncio.wait_for(receive(), timeout)
    finally:
        if client.is_connected:
            with suppress(Exception):
                await asyncio.wait_for(client.stop_notify(rx), 5)


async def verify(client, timeout):
    before = checked_identity(await session(client, IDENTITY_QUERIES, timeout))
    first = await read_page(client, timeout)
    identity_page(first, before[0])
    second = await read_page(client, timeout)
    require(first == second, 'Repeated page reads differ')
    after = checked_identity(await session(client, IDENTITY_QUERIES, timeout))
    require(before == after, 'Reported roles changed during read')
    return dict(address=hex(ADDRESS), length=PAGE_SIZE, agent_side=before[0],
                partner_side=before[1], identity_matches=True, repeated_read_matches=True,
                page_sha256=hashlib.sha256(first).hexdigest(), flash_allowed=False,
                partner_flash_read_verified=False, full_backup_verified=False)


async def probe(address, timeout, attempts, *, verifier=verify, stop=None):
    from bleak import BleakClient, BleakScanner
    for attempt in range(attempts):
        if stop is not None and stop.requested:
            return None
        entered = False
        try:
            logging.info('BLE scan %d/%d (up to 10s): open case now if earbuds are asleep', attempt+1, attempts)
            # Stop scanning as soon as the explicitly selected UUID/address is seen.
            device = await BleakScanner.find_device_by_address(address, timeout=10)
            if stop is not None and stop.requested:
                return None
            if device is None:
                raise ConnectionError('Target not found; keep audio connected')
            kwargs = {'services': [SERVICE]} if attempt % 2 == 0 else {}
            connect_timeout = (12, 20, 30)[min(attempt, 2)]
            logging.info('Device found; connecting (discovery: %s, backend timeout: %ds)', 'RACE only' if kwargs else 'full', connect_timeout)
            async with BleakClient(device, timeout=connect_timeout, **kwargs) as client:
                entered = True
                logging.info('BLE connected; checking device identity')
                if stop is not None and stop.requested:
                    result = None
                else:
                    result = await verifier(client, timeout)
            logging.info('BLE session disconnected')
            return result
        except Exception as exc:
            if bluetooth_unavailable(exc):
                log_bluetooth_unavailable(exc)
                raise
            if entered or attempt + 1 == attempts:
                raise
            logging.warning('Connection attempt failed before queries: %s; next attempt uses alternate discovery mode in 2s. Keep case open.', type(exc).__name__)
            if stop is None:
                await asyncio.sleep(2)
            else:
                await stop.wait(2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address', required=True)
    p.add_argument('--timeout', type=float, default=20)
    p.add_argument('--attempts', type=int, default=3)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        require(0 < a.timeout <= 120 and 1 <= a.attempts <= 5, 'Invalid timeout/attempts')
        print(json.dumps(asyncio.run(probe(a.address, a.timeout, a.attempts)), indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
