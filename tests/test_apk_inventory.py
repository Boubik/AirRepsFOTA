import hashlib
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zipfile
import zlib

from airreps.apk_inventory import dex_classes, inventory


def seal_dex(data):
    data[12:32]=hashlib.sha1(data[32:]).digest()
    struct.pack_into('<I',data,8,zlib.adler32(data[12:])&0xffffffff)
    return bytes(data)


def fixture(name=b'Lcom/airoha/FotaMgr;'):
    # Minimal synthetic table fixture, not an executable valid Android app.
    data=bytearray(152)+bytes((len(name),))+name+b'\0'
    data[:8]=b'dex\n035\0'
    struct.pack_into('<III',data,32,len(data),112,0x12345678)
    struct.pack_into('<IIII',data,56,1,112,1,116)
    struct.pack_into('<II',data,96,1,120)
    struct.pack_into('<I',data,112,152)
    return seal_dex(data)


class ApkInventoryTests(unittest.TestCase):
    def test_relevant_defined_class(self):
        r=dex_classes(fixture())
        self.assertEqual(r['class_definitions'],1)
        self.assertEqual(r['relevant_defined_classes'],['Lcom/airoha/FotaMgr;'])
        self.assertEqual(dex_classes(fixture(b'Lfoo/Bar;'))['relevant_defined_classes'],[])

    def test_bad_checksum_and_rehashed_invalid_bounds(self):
        data=bytearray(fixture())
        data[-2]^=1
        with self.assertRaisesRegex(ValueError,'checksum'):
            dex_classes(data)
        struct.pack_into('<I',data,100,0xfffffff0)
        with self.assertRaisesRegex(ValueError,'bounds'):
            dex_classes(seal_dex(data))

    def test_bad_descriptor_offset(self):
        data=bytearray(fixture())
        struct.pack_into('<I',data,112,0xffffffff)
        with self.assertRaisesRegex(ValueError,'string offset'):
            dex_classes(seal_dex(data))

    def test_static_inventory_and_protection_marker(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'sample.apk'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('AndroidManifest.xml',b'fixture')
                z.writestr('classes.dex',fixture())
                z.writestr('classes2.dex',fixture(b'Lcom/stub/StubApp;'))
                z.writestr('lib/arm64-v8a/libjiagu.so',b'not executed')
            r=inventory(path)
            self.assertEqual(r['apk_sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(len(r['dex']),2)
            self.assertTrue(r['possible_protection_markers'])
            self.assertFalse(r['publisher_authenticity_verified'])
            self.assertFalse(r['method_behavior_verified'])
            self.assertFalse(r['flash_allowed'])

    def test_missing_dex(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'sample.apk'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('AndroidManifest.xml',b'fixture')
            with self.assertRaisesRegex(ValueError,'DEX inventory'):
                inventory(path)
