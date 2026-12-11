#!/usr/bin/env python3
"""Guarded, resumable read-only S505 backup. No firmware update commands."""
import argparse
import asyncio
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from airreps.airreps_fota import require
from airreps.flash_probe import probe
from airreps.range_backup import BLOCKS, TARGET_BLOCKS, check_block, reference, run, bind, SIZE
from airreps.sector_backup import RelayReadinessError
from airreps.audio_keepalive import audio_keepalive
from airreps.devices import choose,bluetooth_unavailable
from airreps.shutdown import StopRequest


@contextmanager
def guard(root):
    # POSIX advisory lock: released even when the process exits unexpectedly.
    require(os.name == 'posix', 'Guarded backup requires macOS/Linux (POSIX file locking)')
    import fcntl
    require(not root.is_symlink(), 'Output cannot be a symlink')
    root.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(root/'.backup.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('Another guarded backup is active') from exc
        require(shutil.disk_usage(root).free >= 16*1024*1024, 'Insufficient free disk space')
        child = None
        if sys.platform == 'darwin':
            child = subprocess.Popen(['/usr/bin/caffeinate', '-i', '-w', str(os.getpid())],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if child.poll() is not None:
                raise RuntimeError('Could not prevent idle sleep')
            logging.info('macOS idle-sleep protection enabled')
        try:
            yield
        finally:
            if child is not None and child.poll() is None:
                child.terminate()
                child.wait()


def progress(root, refs, *, extended=False):
    count = 0
    for start in (TARGET_BLOCKS if extended else BLOCKS):
        path = root/f'{start:06x}'
        if path.exists() or path.is_symlink():
            check_block(path, start, refs)
            count += 1
    return count


def recoverable(exc):
    if bluetooth_unavailable(exc):
        return False
    # Narrow exception: exact observed NACK on the read-only identity relay.
    if isinstance(exc, RelayReadinessError):
        return True
    # Never retry any other failed validation, even if its underlying cause was I/O.
    if isinstance(exc, (ValueError, OSError)) and not isinstance(exc, (TimeoutError, ConnectionError)):
        return False
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    try:
        from bleak.exc import BleakError
    except ImportError:
        BleakError = ()
    if isinstance(exc, BleakError) and str(exc).strip().casefold() in (
            'disconnected', 'service discovery has not been performed yet'):
        return True
    return type(exc) is RuntimeError and isinstance(exc.__cause__, (TimeoutError, ConnectionError))


async def readiness(client, timeout, refs):
    logging.info('Waiting 2s for TWS link to settle')
    await asyncio.sleep(2)
    # A definitive NACK on the initial read-only identity query is the only
    # reason to retry on the same connection. Never reuse a timed-out request.
    for attempt in range(1, 4):
        logging.info('TWS readiness attempt %d/3', attempt)
        try:
            first = await bind(client, timeout, refs)
            break
        except RelayReadinessError:
            if not client.is_connected:
                raise ConnectionError('BLE disconnected during TWS readiness')
            if attempt == 3:
                raise
            delay = 3 * attempt
            logging.warning('Partner rejected read-only identity (0xff); keeping BLE connected, retrying in %ds', delay)
            await asyncio.sleep(delay)
    logging.info('Both sides verified; checking stability again in 2s')
    await asyncio.sleep(2)
    require(await bind(client, timeout, refs) == first, 'Roles changed during readiness check')
    logging.info('TWS ready: Agent=%s, Partner=%s; both identity pages match', *first[0])
    return dict(agent=first[0][0], partner=first[0][1], version=first[1][0],
                readiness_verified=True, readiness_attempts=attempt, flash_allowed=False)


async def resume(address, timeout, root, refs, limit, reconnects, *, extended=False, connect_attempts=3, check_only=False, fast_read=True, batch_blocks=1, stop=None):
    require(batch_blocks in (1,2,4) and (fast_read or batch_blocks == 1), 'Batching requires fast reads (1, 2 or 4 blocks)')
    require(1 <= connect_attempts <= 5, 'Invalid connection attempt limit')
    blocks = TARGET_BLOCKS if extended else BLOCKS
    started = time.monotonic()
    baseline = progress(root, refs, extended=extended)
    target = min(len(blocks), baseline + limit)
    if check_only:
        logging.info('Local checkpoints: %d/%d; readiness check only (no new blocks)', baseline, len(blocks))
    else:
        logging.info('Local checkpoints: %d/%d; session target: %d/%d', baseline, len(blocks), target, len(blocks))
    failures = 0
    while True:
        done = progress(root, refs, extended=extended)
        stopping = stop is not None and stop.requested
        if stopping or (done >= target and not check_only):
            return dict(blocks_verified=done, new_blocks=done-baseline, bytes_per_side=done*SIZE,
                        pilot_complete=progress(root, refs)==len(BLOCKS), reconnects=failures,
                        target_sections_complete=extended and done==len(blocks),
                        elapsed_seconds=round(time.monotonic()-started, 2), fast_read=fast_read, batch_blocks=batch_blocks,
                        paused=stopping and (check_only or done < target),
                        stop_requested=stopping, full_backup_verified=False, flash_allowed=False)
        try:
            async def verify_session(client, reply_timeout):
                if stop is not None and stop.requested:
                    return None
                ready = await readiness(client, reply_timeout, refs)
                if stop is not None and stop.requested:
                    return None
                if check_only:
                    return ready
                initial = ((ready['agent'], ready['partner']), (ready['version'],)*2)
                return await run(client, reply_timeout, root, refs, target-done, extended=extended, initial=initial, fast_read=fast_read, batch_blocks=batch_blocks, stop=stop)
            options = {'stop': stop} if stop is not None else {}
            result = await probe(address, timeout, connect_attempts, verifier=verify_session, **options)
            if stop is not None and stop.requested:
                continue
            if check_only:
                return dict(result, blocks_verified=done, new_blocks=0, reconnects=failures,
                            full_backup_verified=False)
            require(progress(root, refs, extended=extended) > done, 'Backup made no progress')
        except Exception as exc:
            done = progress(root, refs, extended=extended)
            if stop is not None and stop.requested and recoverable(exc):
                logging.warning('Transport failed during requested stop; unfinished group discarded: %s', exc)
                continue
            if not recoverable(exc) or failures >= reconnects:
                logging.error('Stopped with %d/%d verified blocks: %s: %s',done,len(blocks),type(exc).__name__,exc)
                raise
            failures += 1
            delay = min(5*2**(failures-1),30)
            logging.warning('%s; %d/%d saved. Fresh session %d/%d in %ds. If asleep, close the case briefly and reopen during the next scan.',
                            'Partner relay rejected (0xff)' if isinstance(exc, RelayReadinessError) else f'Transport interrupted ({type(exc).__name__}: {exc})',
                            done,len(blocks),failures,reconnects,delay)
            if stop is None:
                await asyncio.sleep(delay)
            else:
                await stop.wait(delay)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address',help='BLE address or UUID; omit to select interactively')
    p.add_argument('--reference',type=Path,default=Path('backups/identity-sector-01'))
    p.add_argument('--out',type=Path,default=Path('backups/range-pilot-01'))
    p.add_argument('--limit-blocks',type=int,default=16)
    p.add_argument('--target-sections',action='store_true',help='Read only inspected .153 destination ranges (excluding separate identity sector)')
    p.add_argument('--timeout',type=float,default=20)
    p.add_argument('--connect-attempts',type=int,default=3,help='Scan/connect attempts per session (default: 3)')
    p.add_argument('--reconnects',type=int,default=3,help='Extra sessions after classified transport failures (default: 3)')
    p.add_argument('--check-only',action='store_true',help='Verify both earbuds twice without reading backup ranges or saving blocks')
    p.add_argument('--fast-read',action=argparse.BooleanOptionalAction,default=True,help='Default 4 KiB reads; use --no-fast-read for 256 B')
    p.add_argument('--batch-blocks',type=int,choices=(1,2,4),default=None,help='Default 4 contiguous blocks in fast mode; 1 for per-block identity checks')
    p.add_argument('--audio-keepalive',action='store_true',help='macOS only: experimental quiet audio stream to current default output')
    p.add_argument('--verbose',action='store_true')
    a=p.parse_args(); logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format='%(asctime)s %(levelname)s %(message)s', datefmt='%H:%M:%S')
    try:
        require(1<=a.limit_blocks<=(len(TARGET_BLOCKS) if a.target_sections else 16) and 0<a.timeout<=120 and 0<=a.reconnects<=10 and 1<=a.connect_attempts<=5,'Invalid limits')
        require((a.reference/'manifest.json').is_file(), 'Missing identity reference; run python -m airreps identity first')
        refs=reference(a.reference)
        batch_blocks = a.batch_blocks if a.batch_blocks is not None else (4 if a.fast_read and not a.check_only else 1)
        require(batch_blocks == 1 or (a.fast_read and not a.check_only), 'Batching requires fast backup')
        require(not (a.audio_keepalive and a.check_only), 'Audio keepalive is for backup, not check-only')
        with guard(a.out), audio_keepalive(a.audio_keepalive):
            logging.info('Battery/lid/charging telemetry unavailable: check manually. For tested S505, try both buds in open, unplugged case; keep Mac awake. Read-only.')
            async def start():
                address = await choose(a.address)
                stop = StopRequest()
                with stop.signals():
                    return await resume(address,a.timeout,a.out,refs,a.limit_blocks,a.reconnects,extended=a.target_sections,connect_attempts=a.connect_attempts,check_only=a.check_only,fast_read=a.fast_read and not a.check_only,batch_blocks=batch_blocks,stop=stop)
            result = asyncio.run(start())
        print(json.dumps(result,indent=2))
        if result.get('paused'):
            logging.info('Paused cleanly; verified checkpoints retained. Resume with the same command.')
            return 130
    except KeyboardInterrupt:
        print('Cancelled; verified checkpoints retained.',file=sys.stderr); return 130
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr); return 1
    return 0


if __name__=='__main__': sys.exit(main())
