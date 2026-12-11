#!/usr/bin/env python3
"""Read the fixed identity page on both earbuds; no mutating commands."""
import argparse
import asyncio
from airreps.outbound_policy import send_readonly
from contextlib import suppress
import hashlib
import json
import logging
import struct
import sys

from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require, session
from airreps.flash_probe import (ADDRESS, PAGE_SIZE, READ_REQUEST, IDENTITY_QUERIES,
                         checked_identity, decode_page, identity_page, read_page, probe)

# Relay format already confirmed for identity/version requests. Inner flash read
# has been verified on the Agent, but relaying it is a hardware experiment.
PARTNER_REQUEST = (b'\x05\x5a' + struct.pack('<H', len(READ_REQUEST)+4)
                   + b'\x01\x0d\x05\x07' + READ_REQUEST)
ACK = bytes.fromhex('055b0300010d00')


def decode_partner_page(frame):
    require(len(frame) >= 14 and frame[:2] == b'\x05\x5d' and
            len(frame) == 4 + int.from_bytes(frame[2:4], 'little') and
            frame[4:8] == b'\x01\x0d\x05\x07', 'Invalid flash relay envelope')
    inner = frame[8:]
    # A relayed read may retain response type 0x5b or be wrapped as an
    # indication (0x5d). Accept only the same strict storage response layout.
    require(inner[:2] in (b'\x05\x5b', b'\x05\x5d'), 'Invalid inner flash type')
    return decode_page(b'\x05\x5b' + inner[2:])


async def read_partner(client, timeout):
    service = client.services.get_service(SERVICE)
    require(service is not None, 'Missing RACE service')
    rx, tx = service.get_characteristic(RX), service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and
            'write' in tx.properties, 'Unexpected characteristics')
    queue = asyncio.Queue()
    assembler = RaceFrames()

    def notify(_, data):
        try:
            for frame in assembler.feed(data): queue.put_nowait(frame)
        except ValueError as exc:
            queue.put_nowait(exc)

    await asyncio.wait_for(client.start_notify(rx, notify), timeout)
    try:
        require(client.is_connected, 'Disconnected before Partner read')
        logging.info('Reading Partner identity page at %#x', ADDRESS)
        await asyncio.wait_for(send_readonly(client, tx, PARTNER_REQUEST), timeout)

        async def receive():
            ack = False
            while True:
                frame = await queue.get()
                if isinstance(frame, Exception): raise frame
                if frame[4:6] == b'\x03\x04':
                    raise ValueError('Unexpected direct flash response during Partner read')
                if frame[4:6] != b'\x01\x0d': continue
                if frame[1] == 0x5b:
                    require(frame == ACK and not ack, 'Relay ACK rejected or duplicated')
                    ack = True
                    continue
                require(ack, 'Partner reply arrived without successful relay ACK')
                return decode_partner_page(frame)

        return await asyncio.wait_for(receive(), timeout)
    finally:
        if client.is_connected:
            with suppress(Exception):
                await asyncio.wait_for(client.stop_notify(rx), 5)


async def verify_pair(client, timeout):
    before = checked_identity(await session(client, IDENTITY_QUERIES, timeout))
    pages = {}
    for role, side, reader in (('agent', before[0], read_page),
                               ('partner', before[1], read_partner)):
        first = await reader(client, timeout)
        identity_page(first, side)
        second = await reader(client, timeout)
        require(first == second, f'{role} repeated reads differ')
        pages[side] = dict(role=role, page_sha256=hashlib.sha256(first).hexdigest(),
                           identity_matches=True, repeated_read_matches=True)
    after = checked_identity(await session(client, IDENTITY_QUERIES, timeout))
    require(before == after, 'Reported roles changed during read')
    require(pages['left']['page_sha256'] != pages['right']['page_sha256'],
            'Unexpected identical page digests for both sides')
    return dict(address=hex(ADDRESS), length=PAGE_SIZE, sides=pages,
                partner_flash_read_verified=True, full_backup_verified=False,
                flash_allowed=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address', required=True)
    p.add_argument('--timeout', type=float, default=20)
    p.add_argument('--attempts', type=int, default=5)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        require(0 < a.timeout <= 120 and 1 <= a.attempts <= 5, 'Invalid timeout/attempts')
        print(json.dumps(asyncio.run(probe(a.address, a.timeout, a.attempts,
                                          verifier=verify_pair)), indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
