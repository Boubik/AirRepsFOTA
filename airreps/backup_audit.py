#!/usr/bin/env python3
"""Offline coverage and integrity audit of checkpoints against .153 packages."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from airreps.airreps_fota import pair, require
from airreps.range_backup import TARGET_BLOCKS, SIZE, SIDES, check_block, reference


def audit(refdir, root, left, right):
    refs=reference(refdir)
    packages=pair(left,right)
    require(packages['left']['filename_version']=='V310.6.505.153','Only .153 coverage plan supported')
    sections=packages['left']['sections']
    require(tuple(a for s in sections[1:] for a in range(s['destination'],s['destination']+s['size'],SIZE))==TARGET_BLOCKS,'Package layout differs from backup plan')
    root=Path(root); refdir=Path(refdir)
    require(root.is_dir() and not root.is_symlink(),'Invalid checkpoint directory')
    manifests={}
    for a in TARGET_BLOCKS:
        path=root/f'{a:06x}'
        if path.exists() or path.is_symlink(): manifests[a]=check_block(path,a,refs)
    report={}
    for side in SIDES:
        entries=[]
        for s in packages[side]['sections']:
            start,size=s['destination'],s['size']
            require(start%SIZE==0 and size%SIZE==0,'Unaligned section')
            addresses=tuple(range(start,start+size,SIZE))
            missing=[a for a in addresses if a!=0x14000 and a not in manifests]
            h=hashlib.sha256()
            if not missing:
                for a in addresses:
                    if a==0x14000:
                        data=(refdir/f'{side}-0x14000.bin').read_bytes()
                        expected=json.loads((refdir/'manifest.json').read_text())['sides'][side]['sha256']
                        require(len(data)==SIZE and hashlib.sha256(data).hexdigest()==expected and hashlib.sha256(data[0x800:0x900]).hexdigest()==refs[side],'Reference changed during audit')
                    else:
                        data=(root/f'{a:06x}'/f'{side}.bin').read_bytes()
                        require(len(data)==SIZE and hashlib.sha256(data).hexdigest()==manifests[a]['sha256'][side],'Checkpoint changed during audit')
                    h.update(data)
            digest=h.hexdigest() if not missing else None
            entries.append(dict(start=hex(start),length=size,verified_bytes=size-len(missing)*SIZE,
                                missing_blocks=len(missing),backup_sha256=digest,target_sha256=s['sha256'],
                                matches_target=(digest==s['sha256']) if digest else None))
        report[side]=entries
    complete=len(manifests)==len(TARGET_BLOCKS)
    return dict(target='V310.6.505.153',blocks_verified=len(manifests),blocks_total=len(TARGET_BLOCKS),
                bytes_per_side=(len(manifests)+1)*SIZE,sections=report,
                target_coverage_complete=complete,full_backup_verified=False,
                atomic_snapshot_verified=False,recovery_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference',required=True,type=Path); p.add_argument('--out',required=True,type=Path)
    p.add_argument('left',type=Path); p.add_argument('right',type=Path)
    a=p.parse_args()
    try: print(json.dumps(audit(a.reference,a.out,a.left,a.right),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr); return 1
    return 0

if __name__=='__main__': sys.exit(main())
