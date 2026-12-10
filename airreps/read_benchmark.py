#!/usr/bin/env python3
"""Experimental larger reads, confined to already backed-up sectors."""
import argparse
import asyncio
import hashlib
import json
import logging
from pathlib import Path
import sys
import time

from airreps.airreps_fota import require
from airreps.flash_probe import probe
from airreps.devices import choose
from airreps.guarded_backup import guard, readiness
from airreps.range_backup import reference, bind, check_block
from airreps.sector_backup import ADDRESSES, LARGE_ADDRESSES, PAGE, SIZE, read_pass


def expected_sectors(path):
    refs = reference(path)
    manifest = json.loads((path/'manifest.json').read_text())
    expected = {}
    for side in ('left', 'right'):
        data = (path/f'{side}-0x14000.bin').read_bytes()
        require(len(data) == SIZE and hashlib.sha256(data).hexdigest() == manifest['sides'][side]['sha256'], 'Reference sector changed')
        require(hashlib.sha256(data[0x800:0x900]).hexdigest() == refs[side], 'Reference identity changed')
        expected[side] = data
    return refs, expected


def expected_window(root, refs):
    # A fixed 32 KiB window from the already verified pilot, never arbitrary flash.
    expected = {'left': bytearray(), 'right': bytearray()}
    for start in LARGE_ADDRESSES[::SIZE//PAGE]:
        path = root/f'{start:06x}'
        m = check_block(path, start, refs)
        for side in expected:
            data = (path/f'{side}.bin').read_bytes()
            require(len(data) == SIZE and hashlib.sha256(data).hexdigest() == m['sha256'][side], 'Benchmark checkpoint changed')
            expected[side].extend(data)
    return {side: bytes(data) for side, data in expected.items()}


async def benchmark(client, timeout, refs, expected, sizes, results, *, addresses=ADDRESSES, large=False):
    size = len(addresses)*PAGE
    ready = await readiness(client, timeout, refs)
    initial = ((ready['agent'],ready['partner']), (ready['version'],)*2)
    for pages in sizes:
        require(pages in ((1,2,4,8,16,32,64,128) if large else (1,2,4,8,16)) and len(addresses)%pages == 0, 'Invalid benchmark size')
        for i, side in enumerate(initial[0]):
            logging.info('Benchmark %d B/request: %s (%s), two passes', pages*PAGE, side, 'partner' if i else 'agent')
            times = []
            for pass_no in (1,2):
                start = time.monotonic()
                data = await read_pass(client, timeout, bool(i), addresses=addresses, chunk_pages=pages, pilot=large, large=large)
                elapsed = max(time.monotonic()-start, .000001)
                require(data == expected[side], f'{side}: benchmark data differs from verified reference')
                require(await bind(client, timeout, refs, expected=initial) == initial, 'Identity changed during benchmark')
                times.append(elapsed)
                logging.info('  Pass %d/2 verified: %.2f KiB/s', pass_no, size/1024/elapsed)
            results.append(dict(bytes_per_request=pages*PAGE, side=side, role='partner' if i else 'agent', bytes_per_pass=size, requests_per_pass=len(addresses)//pages, seconds_per_pass=[round(t,4) for t in times], kib_per_second=round(2*size/1024/sum(times),3), matches_reference=True))
    return dict(results=results, benchmark_complete=True, flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address',help='BLE address or UUID; omit to select interactively')
    p.add_argument('--reference',type=Path,default=Path('backups/identity-sector-01'))
    p.add_argument('--out',type=Path,default=Path('backups/range-pilot-01'),help='Existing backup directory used for advisory lock; no blocks saved')
    p.add_argument('--pages',nargs='+',type=int,choices=(1,2,4,8,16,32,64,128),default=[2,4,8,16])
    p.add_argument('--timeout',type=float,default=10)
    a=p.parse_args(); logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',datefmt='%H:%M:%S')
    logging.getLogger('airreps').setLevel(logging.WARNING)
    results=[]
    try:
        require(0<a.timeout<=60,'Invalid timeout')
        require(a.out.is_dir(),'Use existing backup directory')
        refs,expected=expected_sectors(a.reference)
        large = max(a.pages) > 16
        addresses = LARGE_ADDRESSES if large else ADDRESSES
        sizes=sorted(set(([16] if large else [1])+a.pages))
        with guard(a.out):
            if large:
                expected = expected_window(a.out, refs)
                logging.info('Large benchmark: verified local 32 KiB pilot window; 4 KiB baseline')
            address=asyncio.run(choose(a.address))
            report=asyncio.run(probe(address,a.timeout,3,verifier=lambda c,t:benchmark(c,t,refs,expected,sizes,results,addresses=addresses,large=large)))
        print(json.dumps(report,indent=2))
    except KeyboardInterrupt:
        print(json.dumps(dict(results=results,benchmark_complete=False,error='Cancelled',flash_allowed=False),indent=2)); return 130
    except Exception as exc:
        print(json.dumps(dict(results=results,benchmark_complete=False,error=f'{type(exc).__name__}: {exc}',flash_allowed=False),indent=2)); return 1
    return 0

if __name__=='__main__': sys.exit(main())
