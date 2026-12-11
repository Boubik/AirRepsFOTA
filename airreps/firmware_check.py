"""Offline S505 package checks against a pinned community catalog; never authorizes flashing."""
import argparse
import json
from pathlib import Path
import sys
from airreps.airreps_fota import pair, require
from airreps.backup_audit import audit
from airreps.backup_export import export_sections

CATALOG = 'https://github.com/rcky844/AirFirmwareDL/blob/cbf41944bd087700751cac835a4939e4f0c1a41b/checksums.json'
HASHES = {
    'V310.6.505.153': {'left': '0210e4ad47a913e187178d3d13f1b137a22201cf02ee880ce0f269c8c7eae748', 'right': 'ec7d0057f093958df0792d30f2c88c5adb987badc0c54981c85c4f11e4feec6a'},
    'V310.6.505.190': {'left': '29f19131bf9baf803de8a8661831d945c207b15b674cc89a7595ef2bb05ae029', 'right': '4cd622986c433af0de0bc2356431a9a92a32bffe13a95f36a41575272479db89'},
}


def check(left, right, *, refdir=None, root=None):
    packages = pair(left, right)
    version = packages['left']['filename_version']
    require(version in HASHES, 'No pinned catalog entry for this candidate')
    for side in ('left', 'right'):
        require(packages[side]['sha256'] == HASHES[version][side], f'{side} package differs from pinned catalog')
    report = dict(target=version, catalog=CATALOG, catalog_hashes_match=True,
                  internal_integrity_verified=True, package_sha256=HASHES[version].copy(),
                  backup_audit=None, target_coverage_complete=False,
                  vendor_authenticity_verified=False, upgrade_path_verified=False,
                  power_readiness_verified=False, transaction_verified=False,
                  recovery_verified=False, flash_allowed=False)
    require((refdir is None) == (root is None), 'Both backup paths required for audit')
    if root is not None:
        require(version == 'V310.6.505.153', 'Existing backup coverage plan is .153 only')
        report['backup_audit'] = audit(refdir, root, left, right)
        # Detect package replacement between the two independent parsing steps.
        pair_again = pair(left,right)
        require(all(packages[s]['sha256'] == pair_again[s]['sha256'] for s in ('left','right')), 'Packages changed during audit')
        report['target_coverage_complete'] = report['backup_audit']['target_coverage_complete'] is True
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('left', type=Path)
    p.add_argument('right', type=Path)
    p.add_argument('--audit-backup', action='store_true', help='Also audit existing .153 checkpoints; stop active backup first')
    p.add_argument('--export', type=Path, help='After a complete .153 audit, export original sections to a new private ZIP')
    p.add_argument('--reference', type=Path, default=Path('backups/identity-sector-01'))
    p.add_argument('--out', type=Path, default=Path('backups/range-pilot-01'))
    a = p.parse_args()
    try:
        require(a.export is None or a.audit_backup, '--export requires --audit-backup')
        result = check(a.left,a.right,refdir=a.reference if a.audit_backup else None,root=a.out if a.audit_backup else None)
        if a.export is not None:
            result['export'] = export_sections(a.export,a.reference,a.out,result)
        print(json.dumps(result,indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
