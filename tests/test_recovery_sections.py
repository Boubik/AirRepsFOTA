import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from airreps.firmware_diff import LAYOUT,SIDES
from airreps.firmware_check import HASHES
from airreps.recovery_review import compare_original_sections


def fixture(path,*,change=False,other_identity=False,corrupt=False):
    refs={}
    m=dict(format='airreps-target-sections-v1',installed_version='31.6.505.23',
           target_layout='V310.6.505.153',target_coverage_complete=True,
           bytes_per_side=sum(n for _,n in LAYOUT),
           candidate_package_sha256=HASHES['V310.6.505.153'],
           reference_identity_sha256=refs,sections=[])
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for side in SIDES:
            for addr,n in LAYOUT:
                b=bytearray(n)
                if addr==0x14000:
                    b[0x809:0x816]=b'S505_cc ultra'
                    b[0x81d:0x82c]=b'AB1562AE_ENC+_'+(b'L' if side=='left' else b'R')
                    if other_identity and side=='left':
                        b[0x800]=1
                    refs[side]=hashlib.sha256(b[0x800:0x900]).hexdigest()
                if change and side=='right' and addr==0x15000:
                    b[0]=1
                name=f'original/{side}-{addr:06x}.bin'
                digest=hashlib.sha256(b).hexdigest()
                if corrupt and side=='right' and addr==0x15000:
                    b[0]^=1
                z.writestr(name,b)
                m['sections'].append(dict(side=side,start=hex(addr),length=n,path=name,sha256=digest))
        z.writestr('manifest.json',json.dumps(m))
    return refs


class RecoverySectionTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a=Path(tmp.name)/'a.zip'
        self.b=Path(tmp.name)/'b.zip'
        self.refs=fixture(self.a)

    def test_identical_sections_not_restore_proof(self):
        fixture(self.b)
        r=compare_original_sections(self.a,self.b,self.refs)
        self.assertTrue(r['all_backed_up_bytes_match'])
        self.assertEqual(r['covered_bytes_per_side'],2056192)
        self.assertEqual(sum(map(len,r['per_side'].values())),8)
        for key in ('archive_independence_verified','live_freshness_verified',
                    'full_flash_verified','restore_executed','recovery_verified','flash_allowed'):
            self.assertFalse(r[key])

    def test_one_changed_byte_detected(self):
        fixture(self.b,change=True)
        r=compare_original_sections(self.a,self.b,self.refs)
        self.assertTrue(r['reference_identity_matches'])
        self.assertFalse(r['all_backed_up_bytes_match'])
        self.assertEqual(r['per_side']['right'][1]['changed_bytes'],1)
        self.assertEqual(r['per_side']['right'][1]['differing_4k_blocks'],1)

    def test_different_identity_does_not_compare(self):
        fixture(self.b,other_identity=True)
        r=compare_original_sections(self.a,self.b,self.refs)
        self.assertFalse(r['reference_identity_matches'])
        self.assertFalse(r['all_backed_up_bytes_match'])
        self.assertEqual(r['per_side'],{})

    def test_bad_digest_and_wrong_baseline_fail(self):
        fixture(self.b,corrupt=True)
        with self.assertRaisesRegex(ValueError,'SHA256 mismatch'):
            compare_original_sections(self.a,self.b,self.refs)
        fixture(self.b)
        with self.assertRaisesRegex(ValueError,'differs from baseline'):
            compare_original_sections(self.a,self.b,dict(self.refs,left='0'*64))
        with self.assertRaisesRegex(ValueError,'distinct archive'):
            compare_original_sections(self.a,self.a,self.refs)
