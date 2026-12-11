#!/usr/bin/env python3
"""Read-only S505 identity-sector backup; no erase, write, or restore."""
import argparse
import asyncio
from airreps.outbound_policy import send_readonly
import hashlib
import json
import logging
import os
from pathlib import Path
import struct
import sys
import time

from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require, session
from airreps.flash_probe import identity_page, probe

START, SIZE, PAGE = 0x14000, 4096, 256
ADDRESSES = tuple(range(START, START + SIZE, PAGE))
NAMES = ('build', 'identity', 'identity_partner', 'version', 'version_partner')
LARGE_ADDRESSES = tuple(range(0x15000, 0x1d000, PAGE))
ACK = bytes.fromhex('055b0300010d00')


PILOT_ADDRESSES = range(0x15000, 0x25000, PAGE)
# Destination ranges of the inspected S505 .153 update (identity sector separate).
# No arbitrary flash ranges or gap/staging reads are exposed.
TARGET_RANGES = (range(0x15000, 0x163000, PAGE),
                 range(0x19b000, 0x1a6000, PAGE),
                 range(0x1a6000, 0x242000, PAGE))


def allowed(address, pilot, extended):
    require(not extended or pilot, 'Extended range requires pilot mode')
    return any(address in r for r in TARGET_RANGES) if extended else address in (PILOT_ADDRESSES if pilot else ADDRESSES)


def validate_chunk(address, pages, pilot, extended, fast=False, large=False):
    if large:
        require(pilot and not extended and not fast and pages in (1,2,4,8,16,32,64,128), 'Invalid large benchmark request')
        require(all(address+i*PAGE in LARGE_ADDRESSES for i in range(pages)), 'Outside backed-up benchmark window')
        return
    require(pages in (1, 2, 4, 8, 16), 'Unsupported page count')
    require(not fast or (pilot and pages == 16 and address % SIZE == 0), 'Fast reads require an aligned 4 KiB backup block')
    require(pages == 1 or not (pilot or extended) or fast, 'Multi-page backup requires explicit fast mode')
    require(all(allowed(address+i*PAGE, pilot, extended) for i in range(pages)), 'Address outside allowed range')


def request(address, partner, *, pilot=False, extended=False, pages=1, fast=False, large=False):
    validate_chunk(address, pages, pilot, extended, fast, large)
    inner = struct.pack('<BBHHBBI', 5, 0x5a, 8, 0x0403, 0, pages, address)
    return (b'\x05\x5a' + struct.pack('<H', len(inner)+4) +
            b'\x01\x0d\x05\x07' + inner) if partner else inner


def decode(frame, address, partner, *, pilot=False, extended=False, pages=1, fast=False, large=False):
    validate_chunk(address, pages, pilot, extended, fast, large)
    require(len(frame) >= 6 and len(frame) == 4 + int.from_bytes(frame[2:4], 'little'),
            'Invalid frame length')
    if partner:
        require(frame[:2] == b'\x05\x5d' and frame[4:8] == b'\x01\x0d\x05\x07',
                'Invalid relay envelope')
        frame = frame[8:]
    require(len(frame) >= 7 and frame[0] == 5 and
            frame[1] in ((0x5b, 0x5d) if partner else (0x5b,)) and
            frame[4:6] == b'\x03\x04', 'Unexpected storage response')
    require(len(frame) == 4 + int.from_bytes(frame[2:4], 'little'), 'Invalid inner length')
    require(frame[6] == 0, 'Storage read rejected')
    require(len(frame) == 14 + PAGE*pages, 'Incorrect page length')
    _, storage, _, _, actual = struct.unpack_from('<BBBBI', frame, 6)
    require(storage == 0 and actual == address, 'Address/storage mismatch')
    return frame[14:]


class RelayReadinessError(ValueError):
    """Read-only identity relay rejected; may be retried in a fresh session."""


async def identities(client, timeout):
    result = await session(client, NAMES, timeout)
    for name in NAMES:
        if name not in result:
            raise ValueError(f'Identity/version diagnostics missing query: {name}')
        error = result[name].get('error')
        if error:
            if name == 'identity_partner' and result[name].get('relay_rejected_ff') is True:
                raise RelayReadinessError('Partner identity relay rejected (0xff); TWS readiness unknown')
            if error.startswith('TimeoutError:'):
                raise TimeoutError(f'Diagnostic {name}: reply timed out')
            raise ValueError(f'Diagnostic {name}: {error}')
    require(set(result) == set(NAMES), 'Unexpected identity/version diagnostic entries')
    sides = tuple(result[k]['side'] for k in ('identity', 'identity_partner'))
    versions = tuple(result[k]['version'] for k in ('version', 'version_partner'))
    require(set(sides) == {'left', 'right'}, 'Distinct sides required')
    require(versions == ('31.6.505.23',)*2, 'Only the tested .23 pair is supported')
    return sides, versions


async def read_pass(client, timeout, partner, *, addresses=ADDRESSES, pilot=False, extended=False, chunk_pages=1, fast=False, large=False):
    require(0 < len(addresses) <= (128 if large else 64 if fast else 16) and all(allowed(a, pilot, extended) for a in addresses), 'Invalid read block')
    require(tuple(addresses) == tuple(range(addresses[0], addresses[0]+len(addresses)*PAGE, PAGE)), 'Noncontiguous read block')
    require(chunk_pages in ((1,2,4,8,16,32,64,128) if large else (1,2,4,8,16)) and len(addresses)%chunk_pages == 0, 'Invalid chunk size')
    for address in addresses[::chunk_pages]:
        validate_chunk(address, chunk_pages, pilot, extended, fast, large)
    service = client.services.get_service(SERVICE)
    require(service is not None, 'Missing RACE service')
    rx, tx = service.get_characteristic(RX), service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and
            'write' in tx.properties, 'Unexpected characteristics')
    queue, assembler = asyncio.Queue(), RaceFrames()

    def notify(_, data):
        try:
            for frame in assembler.feed(data):
                queue.put_nowait(frame)
        except ValueError as exc:
            queue.put_nowait(exc)

    received = 0

    async def receive(address):
        nonlocal received
        ack = False
        parts = []
        while True:
            frame = await queue.get()
            if isinstance(frame, Exception):
                raise frame
            cid = frame[4:6]
            if cid not in (b'\x03\x04', b'\x01\x0d'):
                continue
            if partner:
                require(cid == b'\x01\x0d', 'Unexpected direct storage reply')
                if frame[1] == 0x5b:
                    require(frame == ACK and not ack, 'Invalid or duplicate relay ACK')
                    ack = True
                    continue
                require(ack, 'Missing relay ACK')
            else:
                require(cid == b'\x03\x04', 'Unexpected relay reply')
            if chunk_pages == 1:
                data = decode(frame, address, partner, pilot=pilot, extended=extended)
                received = 1
                return data
            # A multi-page request may produce one large response or a stream
            # of ordinary 256-byte responses. Never issue the next request
            # until the entire current chunk is accounted for.
            data_length = len(frame) - (22 if partner else 14)
            if not parts and data_length == chunk_pages * PAGE:
                data = decode(frame, address, partner, pilot=pilot, extended=extended, pages=chunk_pages, fast=fast, large=large)
                received = chunk_pages
                if address == addresses[0] and not fast and not large:
                    logging.info('  Multi-page reply: one frame, %d data bytes', len(data))
                return data
            require(data_length == PAGE, f'Unexpected multi-page response length: frame={len(frame)}, data={data_length}, requested={chunk_pages*PAGE}')
            expected = address + len(parts)*PAGE
            parts.append(decode(frame, expected, partner, pilot=pilot, extended=extended))
            received = len(parts)
            if address == addresses[0] and not fast and not large:
                logging.info('  Multi-page reply: frame %d/%d, address=%#x, data=256 B', len(parts), chunk_pages, expected)
            if len(parts) == chunk_pages:
                return b''.join(parts)

    await asyncio.wait_for(client.start_notify(rx, notify), timeout)
    try:
        pages = []
        for address in addresses[::chunk_pages]:
            if not client.is_connected:
                raise ConnectionError('Disconnected before page read')
            received = 0
            phase = 'write acknowledgement'
            try:
                await asyncio.wait_for(send_readonly(client, tx, request(address, partner, pilot=pilot, extended=extended, pages=chunk_pages, fast=fast, large=large)), timeout)
                phase = 'response'
                pages.append(await asyncio.wait_for(receive(address), timeout))
            except TimeoutError as exc:
                raise TimeoutError(f'Page {address:#x}, partner={partner}: {phase} timed out; validated {received}/{chunk_pages} pages') from exc
        data = b''.join(pages)
    except BaseException:
        # Preserve the original validation/transport failure if cleanup also fails.
        if client.is_connected:
            try:
                await asyncio.wait_for(client.stop_notify(rx), 5)
            except Exception:
                logging.warning('Notification cleanup failed; original error retained')
        raise
    else:
        if client.is_connected:
            await asyncio.wait_for(client.stop_notify(rx), 5)
        return data


async def capture(client, timeout):
    start = time.monotonic()
    initial = await identities(client, timeout)
    images, reports = {}, {}
    for partner, side in enumerate(initial[0]):
        role = 'partner' if partner else 'agent'
        logging.info('Reading %s (%s), two passes of %d pages', side, role, len(ADDRESSES))
        first = await read_pass(client, timeout, bool(partner))
        require(await identities(client, timeout) == initial, 'Identity changed after first pass')
        second = await read_pass(client, timeout, bool(partner))
        require(first == second, f'{side} sector reads differ')
        require(await identities(client, timeout) == initial, 'Identity changed after second pass')
        identity_page(first[0x800:0x900], side)
        images[side] = first
        reports[side] = dict(role=role, version=initial[1][partner], length=len(first),
                             sha256=hashlib.sha256(first).hexdigest(),
                             identity_page_sha256=hashlib.sha256(first[0x800:0x900]).hexdigest())
    require(images['left'] != images['right'], 'Identical left/right sectors')
    return images, dict(start=START, length_per_side=SIZE, sides=reports, passes=2,
                        elapsed_seconds=round(time.monotonic()-start, 2),
                        sector_backup_verified=True, full_backup_verified=False, flash_allowed=False)


def save(out, images, report):
    # Exclusive directory; no overwrite or partial success manifest.
    out = Path(out)
    require(set(images) == {'left', 'right'}, 'Both images required')
    for side, data in images.items():
        require(len(data) == SIZE and hashlib.sha256(data).hexdigest() == report['sides'][side]['sha256'],
                'Image/report mismatch')
    out.mkdir(mode=0o700)
    for side, data in images.items():
        path = out / f'{side}-0x14000.bin'
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        require(path.read_bytes() == data, 'Saved file verification failed')
    with os.fdopen(os.open(out/'manifest.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
        json.dump(report, f, indent=2)
        f.write('\n')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address', required=True)
    p.add_argument('--out', required=True, type=Path, help='New directory in an existing local folder')
    p.add_argument('--timeout', type=float, default=20)
    p.add_argument('--attempts', type=int, default=5)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        require(0 < a.timeout <= 120 and 1 <= a.attempts <= 5, 'Invalid timeout/attempts')
        require(not a.out.exists() and a.out.parent.is_dir(), 'Output must be new, parent must exist')
        images, report = asyncio.run(probe(a.address, a.timeout, a.attempts, verifier=capture))
        print(json.dumps(save(a.out, images, report), indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
