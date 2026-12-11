import os
from pathlib import Path
import hashlib
import unittest

from airreps.fota_codec import crc8, encode_page, decode_page, roundtrip, padded_package, CRC_TABLE
from airreps.workspace_status import START, LENGTH


class CodecTests(unittest.TestCase):
    def test_crc_vectors(self):
        self.assertEqual(CRC_TABLE[:8],(0,0x31,0x62,0x53,0xc4,0xf5,0xa6,0x97))
        self.assertEqual(crc8(b'123456789'),0x45)
        self.assertEqual(crc8(bytes(range(256))),0xa9)
        self.assertEqual(crc8(b'\xff'*256),0xb4)
        self.assertEqual(crc8(bytes(256)),0)

    def test_exact_frame(self):
        data=bytes(range(256))
        frame=encode_page(START,data)
        self.assertEqual(frame,bytes.fromhex('055a090102040001a900402400')+data)
        relay=encode_page(START,data,partner=True)
        self.assertEqual(relay,bytes.fromhex('055a1101010d0507')+frame)
        self.assertEqual(decode_page(frame),(START,data))
        self.assertEqual(decode_page(relay,partner=True),(START,data))

    def test_corruption_and_wrong_route(self):
        f=encode_page(START,bytes(range(256)))
        for bad in (f[:-1],f+b'x',f[:8]+b'\x00'+f[9:],f[:-1]+b'\x00'):
            with self.assertRaises(ValueError): decode_page(bad)
        with self.assertRaises(ValueError): decode_page(f,partner=True)
        with self.assertRaises(ValueError): decode_page(encode_page(START,bytes(256),partner=True))

    def test_workspace_bounds(self):
        for addr in (START-256,START+1,START+LENGTH):
            with self.assertRaises(ValueError): encode_page(addr,bytes(256))
        self.assertEqual(decode_page(encode_page(START+LENGTH-256,bytes(256)))[0],START+LENGTH-256)
        with self.assertRaises(ValueError): encode_page(START,b'x')
        with self.assertRaises(ValueError): padded_package(b'')
        with self.assertRaises(ValueError): padded_package(b'x'*(LENGTH+1))

    def test_roundtrip(self):
        package=b'a'*256+b'\xff'*256+b'b'
        for partner in (False,True):
            r=roundtrip(package,partner=partner)
            self.assertEqual(r['pages_serialized'],2)
            self.assertEqual(r['blank_pages_omitted'],14)
            self.assertEqual(r['request_bytes'],2*(277 if partner else 269))
            self.assertEqual(r['reconstructed_package_sha256'],hashlib.sha256(package).hexdigest())
            self.assertFalse(r['flash_allowed'])

    def test_original_packages_if_available(self):
        root=Path(os.environ.get('FOTA_FIXTURES','fixtures'))
        for side,crc in (('left',0x8e),('right',0xeb)):
            p=next(root.rglob('*153_'+side+'_FotaPackage.bin'),None)
            if p is None: self.skipTest('Private firmware fixtures unavailable')
            data=p.read_bytes()
            self.assertEqual(crc8(data[:256]),crc)
            r=roundtrip(data)
            self.assertEqual((r['pages_serialized'],r['blank_pages_omitted']),(5412,28))
            self.assertEqual(r['request_bytes'],1455828)
            self.assertTrue(r['roundtrip_verified'])
