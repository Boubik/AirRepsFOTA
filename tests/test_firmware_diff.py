import hashlib
import json
import tempfile
from pathlib import Path
import unittest
import zipfile
from airreps.firmware_diff import LAYOUT, SIDES, load_original, difference
from airreps.firmware_check import HASHES


class DiffTests(unittest.TestCase):
    def test_difference_and_uncovered_tail(self):
        r=difference(b'abc',b'axcd')
        self.assertEqual((r['compared_bytes'],r['equal_bytes'],r['changed_bytes']),(3,2,1))
        self.assertEqual(r['candidate_bytes_without_backup'],1)
        self.assertFalse(r['identical'])
        self.assertTrue(difference(b'abc',b'abc')['identical'])

    def test_page_counts(self):
        r=difference(b'a'*8192,b'a'*4096+b'b'*4096)
        self.assertEqual(r['differing_4k_blocks'],1)
        self.assertEqual(r['compared_4k_blocks'],2)
        self.assertEqual(r['changed_percent'],50)

    def test_archive_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'original.zip'
            m=dict(format='airreps-target-sections-v1',installed_version='31.6.505.23',target_layout='V310.6.505.153',
                   target_coverage_complete=True,bytes_per_side=sum(n for _,n in LAYOUT),
                   candidate_package_sha256=HASHES['V310.6.505.153'],reference_identity_sha256={},sections=[])
            data={}
            for side in SIDES:
                for addr,n in LAYOUT:
                    b=bytearray(n)
                    if addr==0x14000:
                        b[0x809:0x816]=b'S505_cc ultra'
                        b[0x81d:0x82c]=b'AB1562AE_ENC+_'+(b'L' if side=='left' else b'R')
                        m['reference_identity_sha256'][side]=hashlib.sha256(b[0x800:0x900]).hexdigest()
                    name=f'original/{side}-{addr:06x}.bin'
                    data[name]=bytes(b)
                    m['sections'].append(dict(side=side,start=hex(addr),length=n,path=name,sha256=hashlib.sha256(b).hexdigest()))
            def save():
                with zipfile.ZipFile(p,'w',compression=zipfile.ZIP_DEFLATED) as z:
                    for name,b in data.items(): z.writestr(name,b)
                    z.writestr('manifest.json',json.dumps(m))
            save()
            self.assertEqual(load_original(p)['left'][0x15000],data['original/left-015000.bin'])
            data['original/left-015000.bin']=b'x'*dict(LAYOUT)[0x15000]
            save()
            with self.assertRaisesRegex(ValueError,'SHA256 mismatch'): load_original(p)
