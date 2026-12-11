"""Test-only discovery for exact S505 private firmware fixture names."""
import os
from pathlib import Path


def fixture_root():
    explicit=os.environ.get('FOTA_FIXTURES')
    if explicit is not None:
        return Path(explicit)
    local=Path('fixtures')
    return local if local.is_dir() else Path('../AirFirmwareDL')


def find_s505_fixtures(root):
    """Select only the exact original S505 catalog filenames, never another model.

    Prefer the catalog version directory over other copies of the same name.
    Missing private packages are skipped by the caller; a selected invalid
    package must still fail the actual firmware integrity tests.
    """
    root=Path(root)
    files={}
    for version in ('153','190'):
        for side in ('left','right'):
            release=f'V310.6.505.{version}'
            name=f'S505_cc ultra_AB1562AE_{release}_{side}_FotaPackage.bin'
            preferred=root/release/name
            if preferred.is_file():
                files[version,side]=preferred
            else:
                matches=sorted(p for p in root.rglob(name) if p.is_file() and p.name==name)
                if matches:
                    files[version,side]=matches[0]
    return files


def firmware_fixture(version,side):
    return find_s505_fixtures(fixture_root()).get((version,side))
