#!/usr/bin/env python3
"""Resumable read-only pilot backup of 64 KiB per S505 .23 earbud."""
import argparse
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import tempfile

from airreps_fota import require
from flash_probe import identity_page, probe
from sector_backup import identities, read_pass, PAGE, SIZE

SIDES = ('left', 'right')
BLOCKS = tuple(range(0x15000, 0x25000, SIZE))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def reference(path):
    path = Path(path)
    m = json.loads((path/'manifest.json').read_text())
    require(m['start'] == 0x14000 and m['length_per_side'] == SIZE and
            m['sector_backup_verified'] is True and m['passes'] == 2, 'Invalid reference backup')
    result = {}
    for side in SIDES:
        data = (path/f'{side}-0x14000.bin').read_bytes()
        entry = m['sides'][side]
        require(len(data) == SIZE and digest(data) == entry['sha256'] and
                entry['version'] == '31.6.505.23', 'Reference backup mismatch')
        page = data[0x800:0x900]
        identity_page(page, side)
        require(digest(page) == entry['identity_page_sha256'], 'Reference identity digest mismatch')
        result[side] = digest(page)
    return result


def check_block(path, start, refs):
    require(not path.is_symlink() and path.is_dir(), 'Invalid checkpoint directory')
    m = json.loads((path/'manifest.json').read_text())
    require(m['start'] == start and m['length_per_side'] == SIZE and m['reference'] == refs and
            m['passes'] == 2 and m['flash_allowed'] is False, 'Checkpoint metadata mismatch')
    for side in SIDES:
        data = (path/f'{side}.bin').read_bytes()
        require(len(data) == SIZE and digest(data) == m['sha256'][side], 'Checkpoint data mismatch')
    return m


def save_block(root, start, refs, images):
    require(start in BLOCKS and set(images) == set(SIDES) and all(len(v)==SIZE for v in images.values()), 'Invalid block')
    final = root/f'{start:06x}'
    require(not final.exists() and not final.is_symlink(), 'Checkpoint exists')
    m = dict(start=start, length_per_side=SIZE, reference=refs, passes=2,
             sha256={s:digest(v) for s,v in images.items()}, flash_allowed=False)
    tmp = Path(tempfile.mkdtemp(prefix='.partial-', dir=root))
    for name, data in [(f'{s}.bin', images[s]) for s in SIDES] + [('manifest.json', json.dumps(m, indent=2).encode())]:
        with os.fdopen(os.open(tmp/name, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), 'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
    check_block(tmp, start, refs)
    tmp.rename(final)
    return m


async def bind(client, timeout, refs):
    initial = await identities(client, timeout)
    for i, side in enumerate(initial[0]):
        page = await read_pass(client, timeout, bool(i), addresses=(0x14800,))
        identity_page(page, side)
        require(digest(page) == refs[side], 'Live identity differs from reference backup')
    require(await identities(client, timeout) == initial, 'Roles changed during identity check')
    return initial


async def run(client, timeout, root, refs, limit):
    initial = await bind(client, timeout, refs)
    done = {}
    for start in BLOCKS:
        path = root/f'{start:06x}'
        if path.exists() or path.is_symlink():
            done[start] = check_block(path, start, refs)
    created = 0
    for start in BLOCKS:
        if start in done: continue
        if created >= limit: break
        addresses = tuple(range(start, start+SIZE, PAGE))
        images = {}
        for i, side in enumerate(initial[0]):
            first = await read_pass(client, timeout, bool(i), addresses=addresses, pilot=True)
            require(await identities(client, timeout) == initial, 'Roles changed during first pass')
            second = await read_pass(client, timeout, bool(i), addresses=addresses, pilot=True)
            require(first == second, 'Repeated block reads differ')
            require(await identities(client, timeout) == initial, 'Roles changed during second pass')
            images[side] = first
        require(await bind(client, timeout, refs) == initial, 'Identity changed during block')
        done[start] = save_block(root, start, refs, images)
        created += 1
        logging.info('Verified block %#x (%d/%d)', start, len(done), len(BLOCKS))
    return dict(blocks_verified=len(done), new_blocks=created, bytes_per_side=len(done)*SIZE,
                pilot_complete=len(done)==len(BLOCKS), full_backup_verified=False, flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address', required=True); p.add_argument('--reference', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path); p.add_argument('--limit-blocks', type=int, default=16)
    p.add_argument('--timeout', type=float, default=20); p.add_argument('--attempts', type=int, default=5)
    a=p.parse_args(); logging.basicConfig(level=logging.INFO)
    try:
        require(1<=a.limit_blocks<=16 and 0<a.timeout<=120 and 1<=a.attempts<=5, 'Invalid limits')
        refs=reference(a.reference)
        require(not a.out.is_symlink(), 'Output cannot be a symlink')
        a.out.mkdir(mode=0o700, exist_ok=True)
        result=asyncio.run(probe(a.address,a.timeout,a.attempts,verifier=lambda c,t:run(c,t,a.out,refs,a.limit_blocks)))
        print(json.dumps(result,indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}', file=sys.stderr); return 1
    return 0


if __name__=='__main__': sys.exit(main())
