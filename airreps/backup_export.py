"""Export audited original target sections, not a flashable recovery image."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile

from airreps.airreps_fota import require
from airreps.range_backup import SIZE, SIDES, TARGET_BLOCKS, check_block, reference


def sha(data):
    return hashlib.sha256(data).hexdigest()


def export_sections(destination, refdir, root, report):
    destination, refdir, root = map(Path, (destination, refdir, root))
    require(destination.suffix.lower() == '.zip', 'Export destination must be a .zip file')
    require(destination.parent.is_dir() and not destination.exists() and not destination.is_symlink(),
            'Export destination must be new, in an existing directory')
    require(report.get('catalog_hashes_match') is True and report.get('target') == 'V310.6.505.153',
            'Verified .153 candidate required')
    audit = report.get('backup_audit')
    require(isinstance(audit,dict) and audit.get('target_coverage_complete') is True
            and audit.get('blocks_verified') == len(TARGET_BLOCKS),
            'Complete verified target-section backup required')
    refs = reference(refdir)
    ref_manifest = json.loads((refdir/'manifest.json').read_text())
    data_by_name = {}
    entries = []
    for side in SIDES:
        sections = audit['sections'][side]
        coverage = []
        for section in sections:
            start, length = int(section['start'],16), section['length']
            require(start % SIZE == 0 and length > 0 and length % SIZE == 0 and section['missing_blocks'] == 0
                    and section['verified_bytes'] == length, 'Incomplete or unaligned section')
            addresses = tuple(range(start,start+length,SIZE))
            coverage.extend(addresses)
            chunks = []
            for addr in addresses:
                if addr == 0x14000:
                    data = (refdir/f'{side}-0x14000.bin').read_bytes()
                    expected = ref_manifest['sides'][side]['sha256']
                    require(sha(data[0x800:0x900]) == refs[side], 'Reference identity changed during export')
                else:
                    require(addr in TARGET_BLOCKS, 'Outside target backup ranges')
                    path = root/f'{addr:06x}'
                    manifest = check_block(path,addr,refs)
                    data = (path/f'{side}.bin').read_bytes()
                    expected = manifest['sha256'][side]
                require(len(data) == SIZE and sha(data) == expected, 'Source changed during export')
                chunks.append(data)
            contents = b''.join(chunks)
            require(sha(contents) == section['backup_sha256'], 'Section differs from completed audit')
            name = f'original/{side}-{start:06x}.bin'
            require(name not in data_by_name, 'Duplicate exported section')
            data_by_name[name] = contents
            entries.append(dict(side=side,start=hex(start),length=length,sha256=sha(contents),path=name))
        require(tuple(coverage) == (0x14000,)+TARGET_BLOCKS, 'Unexpected export coverage')
    manifest = dict(format='airreps-target-sections-v1', installed_version='31.6.505.23',
                    target_layout='V310.6.505.153', sections=entries,
                    reference_identity_sha256=refs, candidate_package_sha256=report['package_sha256'],
                    bytes_per_side=(1+len(TARGET_BLOCKS))*SIZE,
                    target_coverage_complete=True, full_backup_verified=False,
                    atomic_snapshot_verified=False, recovery_verified=False, flash_allowed=False)
    manifest_bytes = (json.dumps(manifest,indent=2)+'\n').encode()
    fd, temp_name = tempfile.mkstemp(prefix='.airreps-export-',suffix='.zip',dir=destination.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd,'w+b') as f:
            with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for name,data in data_by_name.items():
                    z.writestr(name,data)
                z.writestr('manifest.json',manifest_bytes)
            f.flush()
            os.fsync(f.fileno())
        with zipfile.ZipFile(temp) as z:
            require(set(z.namelist()) == set(data_by_name)|{'manifest.json'} and len(z.namelist()) == len(data_by_name)+1,
                    'Export archive members differ')
            require(z.testzip() is None and z.read('manifest.json') == manifest_bytes,'Export archive verification failed')
            for name,data in data_by_name.items():
                require(z.read(name) == data,'Export archive data mismatch')
        # Same-directory hard link publishes a complete, verified file without
        # overwriting an existing path, even if another process created it.
        os.link(temp,destination)
        return dict(path=str(destination),sha256=sha(temp.read_bytes()),sections=len(entries),
                    bytes_per_side=manifest['bytes_per_side'],archive_verified=True,
                    full_backup_verified=False,recovery_verified=False,flash_allowed=False)
    finally:
        temp.unlink(missing_ok=True)
