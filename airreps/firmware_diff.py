"""Offline comparison of audited S505 original sections with candidate packages."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

from airreps.airreps_fota import inspect, require
from airreps.firmware_check import check, HASHES
from airreps.flash_probe import identity_page

LAYOUT = ((0x14000,4096),(0x15000,1368064),(0x19b000,45056),(0x1a6000,638976))
SIDES = ('left','right')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_original(path):
    path = Path(path)
    require(path.stat().st_size <= 16*1024*1024, 'Unexpected archive size')
    with zipfile.ZipFile(path) as z:
        expected = {'manifest.json'} | {f'original/{side}-{addr:06x}.bin' for side in SIDES for addr,_ in LAYOUT}
        require(set(z.namelist()) == expected and len(z.namelist()) == len(expected), 'Unexpected archive members')
        require(z.getinfo('manifest.json').file_size <= 65536, 'Oversized manifest')
        m = json.loads(z.read('manifest.json'))
        require(m['format']=='airreps-target-sections-v1' and m['installed_version']=='31.6.505.23'
                and m['target_layout']=='V310.6.505.153' and m['target_coverage_complete'] is True
                and m['bytes_per_side']==sum(n for _,n in LAYOUT), 'Unexpected archive metadata')
        require(m['candidate_package_sha256']==HASHES['V310.6.505.153'], 'Unknown backup target')
        require(len(m['sections'])==8, 'Unexpected section count')
        images = {s:{} for s in SIDES}
        for entry in m['sections']:
            side, addr = entry['side'], int(entry['start'],16)
            require(side in SIDES and addr in dict(LAYOUT) and addr not in images[side], 'Unexpected or duplicate section')
            n = dict(LAYOUT)[addr]
            name = f'original/{side}-{addr:06x}.bin'
            require(entry['path']==name and entry['length']==n and z.getinfo(name).file_size==n, 'Invalid section size or path')
            data = z.read(name)
            require(len(data)==n and sha(data)==entry['sha256'], 'Original section SHA256 mismatch')
            images[side][addr]=data
        for side in SIDES:
            require(set(images[side])==set(dict(LAYOUT)), 'Incomplete original coverage')
            page=images[side][0x14000][0x800:0x900]
            identity_page(page,side)
            require(sha(page)==m['reference_identity_sha256'][side], 'Original identity hash mismatch')
    return images


def difference(old,new):
    n=min(len(old),len(new))
    changed=sum(a!=b for a,b in zip(old,new))
    return dict(original_bytes=len(old), candidate_bytes=len(new), compared_bytes=n,
                equal_bytes=n-changed, changed_bytes=changed,
                changed_percent=round(100*changed/n,4) if n else None,
                differing_4k_blocks=sum(old[i:min(i+4096,n)]!=new[i:min(i+4096,n)] for i in range(0,n,4096)),
                compared_4k_blocks=(n+4095)//4096,
                candidate_bytes_without_backup=max(0,len(new)-n),
                original_bytes_outside_candidate=max(0,len(old)-n),
                identical=old==new)


def compare_archive(archive,left,right):
    images=load_original(archive)
    verified=check(left,right)
    results={}
    for side,path in zip(SIDES,(left,right)):
        report,image=inspect(path,with_image=True)
        require(report['sha256']==verified['package_sha256'][side], 'Candidate changed during comparison')
        candidate={s['destination']:image[s['source']-report['payload_offset']:s['source']-report['payload_offset']+s['size']] for s in report['sections']}
        entries=[]
        for addr in sorted(set(images[side])|set(candidate)):
            entries.append(dict(address=hex(addr),**difference(images[side].get(addr,b''),candidate.get(addr,b''))))
        results[side]=entries
    return dict(installed='31.6.505.23',candidate=verified['target'],
                archive_integrity_verified=True,catalog_hashes_match=True,
                per_side=results,
                original_left_vs_right=[dict(address=hex(addr),**difference(images['left'][addr],images['right'][addr])) for addr,_ in LAYOUT],
                comparison='Absolute address comparison within matching section starts; not a semantic diff or delta update plan',
                recovery_verified=False,upgrade_path_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path)
    p.add_argument('left',type=Path)
    p.add_argument('right',type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(compare_archive(a.archive,a.left,a.right),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
