#!/usr/bin/env python3
"""Offline-only update assessment. No Bluetooth access or flash commands."""
import argparse
import json
import sys
from pathlib import Path

from airreps.airreps_fota import TWS_SEQUENCE, decode_query, pair, require


def assess(snapshot, left, right):
    """Re-decode captured replies and compare them to the original packages."""
    require(isinstance(snapshot, dict), 'Expected diagnostic JSON object')
    queries = snapshot.get('queries')
    require(isinstance(queries, dict) and set(queries) == set(TWS_SEQUENCE),
            'Complete TWS probe required')
    decoded = {}
    for name in TWS_SEQUENCE:
        entry = queries[name]
        require(isinstance(entry, dict) and 'error' not in entry and
                isinstance(entry.get('hex'), str), f'Missing raw response: {name}')
        decoded[name] = decode_query(name, bytes.fromhex(entry['hex']))
        require(all(entry.get(k) == v for k, v in decoded[name].items()),
                f'Raw and decoded fields disagree: {name}')
    packages = pair(left, right)
    sides = {}
    for suffix in ('', '_partner'):
        identity = decoded['identity'+suffix]
        side = identity['side']
        require(side not in sides, 'Duplicate earbud side')
        package = packages[side]
        require(all(identity[k] == package['embedded_identity'][k]
                    for k in ('model', 'hardware', 'side')), 'Hardware mismatch')
        # Full original container, not its compressed payload or expanded image.
        size = package['payload_offset'] + package['compressed_size']
        sections = [{'start': s['destination'], 'length': s['size']}
                    for s in package['sections']]
        records = []
        for record in decoded['tws_partition'+suffix]['records']:
            start, length = record['candidate_start'], record['candidate_length']
            overlap = [i for i, s in enumerate(sections)
                       if start < s['start']+s['length'] and s['start'] < start+length]
            records.append(dict(record, end_exclusive=start+length,
                                free_after_package=length-size,
                                overlapping_sections=overlap,
                                fits_without_target_overlap=length>=size and not overlap))
        require(not (records[0]['candidate_start'] < records[1]['end_exclusive'] and
                     records[1]['candidate_start'] < records[0]['end_exclusive']),
                'Reported partition records overlap')
        sides[side] = dict(role=identity['role'], installed=decoded['version'+suffix]['version'],
                           state_hex=decoded['state'+suffix]['state_hex'], package_bytes=size,
                           package_sha256=package['sha256'], records=records,
                           proposed_backup_ranges=sections)
    require(set(sides)=={'left','right'}, 'Both sides required')
    blockers = ['Upgrade path and package authenticity not verified',
                'Physical side mapping and snapshot freshness not verified',
                'Partition meanings, flash bounds and FOTA state semantics not verified',
                'Backup, recovery and actual TWS update protocol not verified']
    if sides['left']['installed'] != sides['right']['installed']:
        blockers.append('Installed versions differ')
    if sides['left']['state_hex'] != sides['right']['state_hex']:
        blockers.append('Reported states differ')
    if sides['left']['records'] != sides['right']['records']:
        # Compare layout only: free capacity depends on the input package size.
        fields = ('kind','selector','unknown','candidate_start','candidate_length')
        layout = lambda side: [tuple(r[k] for k in fields) for r in sides[side]['records']]
        if layout('left') != layout('right'):
            blockers.append('Reported partition layouts differ')
    if any(not any(r['fits_without_target_overlap'] for r in s['records']) for s in sides.values()):
        blockers.append('No non-overlapping reported region large enough for package on both sides')
    return dict(target_filename_version=packages['left']['filename_version'], sides=sides,
                compatibility_verified=False, flash_allowed=False, blockers=blockers)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot', type=Path)
    p.add_argument('left', type=Path)
    p.add_argument('right', type=Path)
    args = p.parse_args()
    try:
        report = assess(json.loads(args.snapshot.read_text(encoding='utf-8')), args.left, args.right)
        print(json.dumps(report, indent=2))
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
