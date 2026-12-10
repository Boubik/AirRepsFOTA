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

from airreps_fota import require
from flash_probe import probe
from range_backup import BLOCKS, TARGET_BLOCKS, check_block, reference, run, SIZE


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
    # Never retry a failed validation, even if its underlying cause was I/O.
    if isinstance(exc, (ValueError, OSError)) and not isinstance(exc, (TimeoutError, ConnectionError)):
        return False
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    return type(exc) is RuntimeError and isinstance(exc.__cause__, (TimeoutError, ConnectionError))


async def resume(address, timeout, root, refs, limit, reconnects, *, extended=False, connect_attempts=3):
    require(1 <= connect_attempts <= 5, 'Invalid connection attempt limit')
    blocks = TARGET_BLOCKS if extended else BLOCKS
    started = time.monotonic()
    baseline = progress(root, refs, extended=extended)
    target = min(len(blocks), baseline + limit)
    logging.info('Local checkpoints: %d/%d; session target: %d/%d', baseline, len(blocks), target, len(blocks))
    failures = 0
    while True:
        done = progress(root, refs, extended=extended)
        if done >= target:
            return dict(blocks_verified=done, new_blocks=done-baseline, bytes_per_side=done*SIZE,
                        pilot_complete=progress(root, refs)==len(BLOCKS), reconnects=failures,
                        target_sections_complete=extended and done==len(blocks),
                        elapsed_seconds=round(time.monotonic()-started, 2),
                        full_backup_verified=False, flash_allowed=False)
        try:
            await probe(address, timeout, connect_attempts, verifier=lambda c,t:run(c,t,root,refs,target-done,extended=extended))
            require(progress(root, refs, extended=extended) > done, 'Backup made no progress')
        except Exception as exc:
            done = progress(root, refs, extended=extended)
            if not recoverable(exc) or failures >= reconnects:
                logging.error('Stopped with %d/%d verified blocks: %s: %s',done,len(blocks),type(exc).__name__,exc)
                raise
            failures += 1
            delay = min(5*2**(failures-1),30)
            logging.warning('Transport interrupted; %d/%d saved. Reconnect %d/%d in %ds. Keep lid open and both buds charged.',done,len(blocks),failures,reconnects,delay)
            await asyncio.sleep(delay)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address',required=True)
    p.add_argument('--reference',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--limit-blocks',type=int,default=16)
    p.add_argument('--target-sections',action='store_true',help='Read only inspected .153 destination ranges (excluding separate identity sector)')
    p.add_argument('--timeout',type=float,default=20)
    p.add_argument('--connect-attempts',type=int,default=3,help='Scan/connect attempts per session (default: 3)')
    p.add_argument('--reconnects',type=int,default=3,help='Extra sessions after classified transport failures (default: 3)')
    p.add_argument('--verbose',action='store_true')
    a=p.parse_args(); logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s', datefmt='%H:%M:%S')
    if not a.verbose: logging.getLogger('airreps').setLevel(logging.WARNING)
    try:
        require(1<=a.limit_blocks<=(len(TARGET_BLOCKS) if a.target_sections else 16) and 0<a.timeout<=120 and 0<=a.reconnects<=10 and 1<=a.connect_attempts<=5,'Invalid limits')
        refs=reference(a.reference)
        with guard(a.out):
            logging.info('Battery/lid/charging telemetry unavailable: check manually. Keep Mac awake and buds connected. Read-only.')
            result=asyncio.run(resume(a.address,a.timeout,a.out,refs,a.limit_blocks,a.reconnects,extended=a.target_sections,connect_attempts=a.connect_attempts))
        print(json.dumps(result,indent=2))
    except KeyboardInterrupt:
        print('Cancelled; verified checkpoints retained.',file=sys.stderr); return 130
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr); return 1
    return 0


if __name__=='__main__': sys.exit(main())
