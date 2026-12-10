import copy
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from airreps.airreps_fota import TWS_SEQUENCE, decode_query
from airreps.preflight import assess
from tests.test_hardware_trace import RESPONSES


def snapshot():
    return {'queries': {name: decode_query(name, bytes.fromhex(RESPONSES[name][-1]))
                        for name in TWS_SEQUENCE}}


def package_pair(size=1400000):
    return {side: dict(embedded_identity=dict(model='S505_cc ultra', hardware='AB1562AE_ENC+', side=side),
                       payload_offset=4096, compressed_size=size-4096,
                       sections=[dict(destination=0x14000,size=4096),
                                 dict(destination=0x1a6000,size=0x9c000)],
                       filename_version='V310.6.505.153', sha256='0'*64)
            for side in ('left','right')}


class PreflightTests(unittest.TestCase):
    def test_candidate_fit_and_overlap(self):
        with patch('airreps.preflight.pair', return_value=package_pair()):
            r=assess(snapshot(),None,None)
        self.assertFalse(r['flash_allowed'])
        self.assertEqual(r['sides']['left']['role'],'partner')
        for s in r['sides'].values():
            self.assertTrue(s['records'][0]['fits_without_target_overlap'])
            self.assertEqual(s['records'][0]['free_after_package'],0x1bb000-1400000)
            self.assertEqual(s['records'][1]['overlapping_sections'],[1])
            self.assertFalse(s['records'][1]['fits_without_target_overlap'])

    def test_tampered_decoded_fields(self):
        s=snapshot(); s['queries']['version']['version']='31.6.505.999'
        with self.assertRaisesRegex(ValueError,'disagree'): assess(s,None,None)

    def test_incomplete_snapshot(self):
        s=snapshot(); del s['queries']['state_partner']
        with self.assertRaisesRegex(ValueError,'Complete TWS'): assess(s,None,None)

    def test_duplicate_sides(self):
        s=snapshot(); entry=s['queries']['identity_partner']
        raw=bytes.fromhex(entry['hex']).replace(b'ENC+_L',b'ENC+_R')
        s['queries']['identity_partner']=decode_query('identity_partner',raw)
        with patch('airreps.preflight.pair',return_value=package_pair()):
            with self.assertRaisesRegex(ValueError,'Duplicate'): assess(s,None,None)

    def test_oversized_package(self):
        with patch('airreps.preflight.pair',return_value=package_pair(0x1bb001)):
            r=assess(snapshot(),None,None)
        self.assertTrue(any('No non-overlapping' in x for x in r['blockers']))
        self.assertFalse(r['flash_allowed'])

    def test_real_packages(self):
        root=Path(os.environ.get('FOTA_FIXTURES','fixtures'))
        for version in ('153','190'):
            paths=[next(root.rglob(f'*{version}_{side}_FotaPackage.bin'),None) for side in ('left','right')]
            if not all(paths): self.skipTest('Private packages unavailable')
            r=assess(snapshot(),*paths)
            for side,path in zip(('left','right'),paths):
                s=r['sides'][side]
                self.assertEqual(s['package_bytes'],path.stat().st_size)
                self.assertTrue(s['records'][0]['fits_without_target_overlap'])
                self.assertEqual(s['records'][1]['overlapping_sections'],[3])
            self.assertFalse(r['flash_allowed'])
