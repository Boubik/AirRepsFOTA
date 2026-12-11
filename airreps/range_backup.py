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
import time
import shutil

from airreps.airreps_fota import require
from airreps.flash_probe import identity_page, probe
from airreps.sector_backup import identities, read_pass, PAGE, SIZE, TARGET_RANGES

SIDES = ('left', 'right')
BLOCKS = tuple(range(0x15000, 0x25000, SIZE))
TARGET_BLOCKS = tuple(a for r in TARGET_RANGES for a in range(r.start, r.stop, SIZE))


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
    require(all((path/name).is_file() and not (path/name).is_symlink() for name in ('manifest.json', 'left.bin', 'right.bin')), 'Invalid checkpoint file')
    m = json.loads((path/'manifest.json').read_text())
    require(m['start'] == start and m['length_per_side'] == SIZE and m['reference'] == refs and
            m['passes'] == 2 and m['flash_allowed'] is False, 'Checkpoint metadata mismatch')
    for side in SIDES:
        data = (path/f'{side}.bin').read_bytes()
        require(len(data) == SIZE and digest(data) == m['sha256'][side], 'Checkpoint data mismatch')
    return m


def save_block(root, start, refs, images, *, extended=False):
    require(shutil.disk_usage(root).free >= 1024*1024, 'Insufficient free disk space')
    require(start in (TARGET_BLOCKS if extended else BLOCKS) and set(images) == set(SIDES) and all(len(v)==SIZE for v in images.values()), 'Invalid block')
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


async def bind(client, timeout, refs, *, expected=None):
    initial = await identities(client, timeout)
    if expected is not None:
        require(initial == expected, 'Identity changed before binding')
    for i, side in enumerate(initial[0]):
        page = await read_pass(client, timeout, bool(i), addresses=(0x14800,))
        identity_page(page, side)
        require(digest(page) == refs[side], 'Live identity differs from reference backup')
    require(await identities(client, timeout) == initial, 'Roles changed during identity check')
    return initial


async def run(client, timeout, root, refs, limit, *, extended=False, initial=None, fast_read=False, batch_blocks=1, stop=None):
    require(batch_blocks in (1,2,4) and (fast_read or batch_blocks == 1), 'Batching requires fast reads (1, 2 or 4 blocks)')
    blocks = TARGET_BLOCKS if extended else BLOCKS
    if initial is None:
        logging.info('Checking live identities against reference backup')
        initial = await bind(client, timeout, refs)
    else:
        logging.info('Reusing immediately preceding verified readiness in this BLE session')
    logging.info('Identity verified: Agent=%s, Partner=%s, firmware=%s', *initial[0], initial[1][0])
    done = {}
    for start in blocks:
        path = root/f'{start:06x}'
        if path.exists() or path.is_symlink():
            done[start] = check_block(path, start, refs)
    created = 0
    started = time.monotonic()
    logging.info('Validated %d/%d local checkpoints; starting up to %d new blocks', len(done), len(blocks), limit)
    pending = [a for a in blocks if a not in done][:limit]
    while pending:
        if stop is not None and stop.requested:
            logging.info('Stop requested at verified checkpoint boundary; no further reads')
            break
        start = pending.pop(0)
        group = [start]
        crosscheck = fast_read and created == 0
        # The first new block always uses the original mixed-size cross-check.
        # Never batch across a gap or an existing checkpoint.
        while not crosscheck and pending and len(group) < batch_blocks and pending[0] == group[-1]+SIZE:
            group.append(pending.pop(0))
        logging.info('Block %d/%d at %#x: reading %d KiB per side twice (%d checkpoints)', len(done)+1, len(blocks), start, len(group)*SIZE//1024, len(group))
        addresses = tuple(range(start, start+len(group)*SIZE, PAGE))
        images = {}
        if crosscheck:
            logging.info('  First new block: cross-check 256 B against 4 KiB reads on both sides')
        for i, side in enumerate(initial[0]):
            logging.info('  %s (%s): pass 1/2', side, 'partner' if i else 'agent')
            first = await read_pass(client, timeout, bool(i), addresses=addresses, pilot=True, extended=extended, chunk_pages=16 if fast_read and not crosscheck else 1, fast=fast_read and not crosscheck)
            require(await identities(client, timeout) == initial, 'Roles changed during first pass')
            logging.info('  %s: pass 2/2 and compare', side)
            second = await read_pass(client, timeout, bool(i), addresses=addresses, pilot=True, extended=extended, chunk_pages=16 if fast_read else 1, fast=fast_read)
            require(first == second, 'Repeated block reads differ')
            if i == 0:
                require(await identities(client, timeout) == initial, 'Roles changed during second pass')
            images[side] = first
        logging.info('  Rechecking identity and saving checkpoint')
        require(await bind(client, timeout, refs, expected=initial) == initial, 'Identity changed during block')
        # No checkpoint in this group is published before both passes and
        # the final identity binding agree. Store original 4 KiB checkpoints.
        for j, block in enumerate(group):
            slices = {side: data[j*SIZE:(j+1)*SIZE] for side,data in images.items()}
            done[block] = save_block(root, block, refs, slices, extended=extended)
            created += 1
        elapsed = max(time.monotonic()-started, 0.001)
        remaining = min(len(blocks)-len(done), limit-created)
        logging.info('Verified through block %#x (%d/%d, %.1f%%); %.2f KiB/s saved (both sides), batch ETA ~%.0fs',
                     group[-1], len(done), len(blocks), 100*len(done)/len(blocks),
                     created*SIZE*2/1024/elapsed, remaining*elapsed/created)
    return dict(blocks_verified=len(done), new_blocks=created, bytes_per_side=len(done)*SIZE,
                pilot_complete=all(b in done for b in BLOCKS),
                target_sections_complete=extended and len(done)==len(blocks),
                full_backup_verified=False, flash_allowed=False, fast_read=fast_read)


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
