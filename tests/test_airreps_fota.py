import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from airreps.airreps_fota import inspect, pair, decode_build, RaceFrames

class Tests(unittest.TestCase):
    def setUp(self):
        root = Path(os.environ.get('FOTA_FIXTURES', 'fixtures'))
        self.left = next(root.rglob('*190_left_FotaPackage.bin'), None)
        self.right = next(root.rglob('*190_right_FotaPackage.bin'), None)
    def fixtures(self):
        if not self.left or not self.right: self.skipTest('Original firmware fixtures not present')
    def test_pair(self):
        self.fixtures()
        r=pair(self.left,self.right)
        self.assertEqual(r['matching_sections'],[1,2,3])
        self.assertEqual(r['left']['decompressed_size'],2072576)
        self.assertFalse(r['flash_allowed'])
    def test_swapped(self):
        self.fixtures()
        with self.assertRaises(ValueError): pair(self.right,self.left)
    def test_corrupted(self):
        self.fixtures()
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/self.left.name
            b=bytearray(self.left.read_bytes()); b[-1]^=1; p.write_bytes(b)
            with self.assertRaisesRegex(ValueError,'Global SHA256'): inspect(p)
    def test_inner_checksum(self):
        self.fixtures()
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/self.left.name
            b=bytearray(self.left.read_bytes()); b[0x16e]^=1
            b[:32]=hashlib.sha256(b[256:]).digest(); p.write_bytes(b)
            with self.assertRaisesRegex(ValueError,'Section 0 SHA256'): inspect(p)
    def test_reply(self):
        payload=b'\0'*20+b'AB1562E_SDK_\0'+b'\0'*30+b'2023/10/30 12:21:29\0'
        frame=b'\x05\x5b'+(len(payload)+2).to_bytes(2,'little')+b'\x08\x1e'+payload
        self.assertEqual(decode_build(frame),['AB1562E_SDK_','2023/10/30 12:21:29'])
        self.assertIsNone(decode_build(bytes.fromhex('055d0500d60c000064')))
        with self.assertRaises(ValueError): decode_build(frame[:20])
    def test_fragments(self):
        frame=bytes.fromhex('055b0600081e41424344')
        event=bytes.fromhex('055d0500d60c000064')
        parser=RaceFrames()
        self.assertEqual(parser.feed(frame[:3]),[])
        self.assertEqual(parser.feed(frame[3:7]),[])
        self.assertEqual(parser.feed(frame[7:]+event),[frame,event])
        self.assertEqual(decode_build(frame),['ABCD'])
    def test_bad_frame(self):
        with self.assertRaises(ValueError): RaceFrames().feed(b'\x00\x00\x00\x00')
if __name__=='__main__': unittest.main()
