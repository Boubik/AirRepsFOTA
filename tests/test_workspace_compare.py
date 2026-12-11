import hashlib
import os
from pathlib import Path
import struct
import unittest

from airreps.workspace_compare import compare, scenarios, decode_hash_response, validate_range
from airreps.workspace_status import START, LENGTH, SECTOR


class WorkspaceCompareTests(unittest.TestCase):
    def test_unknown_never_resolved(self):
        r=compare(b'x',None)
        self.assertEqual(r['unknown_sectors'],1)
        self.assertFalse(r['model_resolved'])
        self.assertFalse(r['simulated_readback_verified'])
        self.assertIsNone(r['reconstructed_package_sha256'])
        self.assertEqual(r['skipped_program_pages'],0)

    def test_erased_identical_dirty_and_partial(self):
        package=b'x'*4097
        r=scenarios(package)
        self.assertEqual(r['erased']['modeled_erase_sectors'],0)
        self.assertEqual(r['erased']['modeled_program_pages'],17)
        self.assertEqual(r['matching_prefix']['identical_sectors'],1)
        self.assertEqual(r['matching_prefix']['modeled_program_pages'],1)
        self.assertEqual(r['identical']['modeled_program_pages'],0)
        self.assertEqual(r['dirty']['modeled_erase_sectors'],2)
        for name in ('erased','matching_prefix','identical','dirty'):
            self.assertTrue(r[name]['simulated_readback_verified'])
            self.assertEqual(r[name]['reconstructed_package_sha256'],hashlib.sha256(package).hexdigest())
            self.assertFalse(r[name]['flash_allowed'])

    def test_dirty_padding_must_not_be_skipped(self):
        p=b'x'
        current=p+b'\xff'*(SECTOR-2)+b'\x00'
        r=compare(p,current)
        self.assertEqual(r['dirty_sectors'],1)
        self.assertEqual(r['modeled_erase_sectors'],1)
        self.assertEqual(r['modeled_program_pages'],1)
        self.assertTrue(r['simulated_readback_verified'])

    def test_blank_target_clears_dirty_sector(self):
        r=compare(b'\xff'*SECTOR,b'\x00'*SECTOR)
        self.assertEqual(r['modeled_erase_sectors'],1)
        self.assertEqual(r['modeled_program_pages'],0)
        self.assertTrue(r['simulated_readback_verified'])

    def test_partial_snapshot_rejected(self):
        for data in (b'x',b'x'*(SECTOR+1),bytearray(SECTOR)):
            with self.assertRaises(ValueError): compare(b'x',data)

    def test_hash_response_profile(self):
        digest=hashlib.sha256(b'x'*SECTOR).digest()
        frame=bytes.fromhex('055d2e0031040001ff00')+struct.pack('<II',START,SECTOR)+digest
        self.assertEqual(decode_hash_response(frame,START,SECTOR),digest)
        for bad in (frame[:-1],frame+b'x',frame[:6]+b'\xff'+frame[7:],frame[:8]+b'\x00'+frame[9:]):
            with self.assertRaises(ValueError): decode_hash_response(bad,START,SECTOR)
        with self.assertRaises(ValueError): decode_hash_response(frame,START+SECTOR,SECTOR)
        with self.assertRaises(ValueError): decode_hash_response(frame,START,2*SECTOR)

    def test_range_bounds(self):
        for a,n in ((START-1,SECTOR),(START,LENGTH+SECTOR),(START,0),(START,1),(START+LENGTH,SECTOR)):
            with self.assertRaises(ValueError): validate_range(a,n)
        validate_range(START,LENGTH)

    def test_real_packages_if_available(self):
        root=Path(os.environ.get('FOTA_FIXTURES','fixtures'))
        for side in ('left','right'):
            p=next(root.rglob('*153_'+side+'_FotaPackage.bin'),None)
            if p is None: self.skipTest('Private firmware fixtures unavailable')
            r=scenarios(p.read_bytes())
            self.assertEqual(r['erased']['modeled_program_pages'],5412)
            self.assertEqual(r['matching_prefix']['modeled_program_pages'],2706)
            self.assertEqual(r['matching_prefix']['identical_sectors'],170)
            self.assertEqual(r['identical']['identical_sectors'],340)
            self.assertEqual(r['dirty']['modeled_erase_sectors'],340)
