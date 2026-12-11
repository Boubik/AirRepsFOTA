import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from airreps.apk_survey import dex_metadata,resource_hints,survey
from airreps.apk_inventory import dex_classes
from tests.test_apk_inventory import fixture,seal_dex


def protected_fixture():
    data=bytearray(fixture())
    end=len(data)
    struct.pack_into('<II',data,104,end-152,152)
    data.extend(b'opaque trailer')
    struct.pack_into('<I',data,32,len(data))
    data=bytearray(seal_dex(data))
    data[12]^=1
    import zlib
    struct.pack_into('<I',data,8,zlib.adler32(data[12:])&0xffffffff)
    return bytes(data)


def resources(texts,utf8=True):
    strings=bytearray()
    offsets=[]
    for s in texts:
        offsets.append(len(strings))
        if utf8:
            b=s.encode()
            strings.extend(bytes((len(s),len(b)))+b+b'\0')
        else:
            b=s.encode('utf-16le')
            strings.extend(struct.pack('<H',len(b)//2)+b+b'\0\0')
    start=28+4*len(offsets)
    pool=struct.pack('<HH6I',1,28,start+len(strings),len(offsets),0,256 if utf8 else 0,start,0)
    pool+=struct.pack('<'+'I'*len(offsets),*offsets)+strings
    return struct.pack('<HHII',2,12,len(pool)+12,0)+pool


class SurveyTests(unittest.TestCase):
    def test_checksum_failure_not_accepted_as_executable(self):
        data=protected_fixture()
        r=dex_metadata(data)
        self.assertEqual(r['declared_class_count'],1)
        self.assertEqual(r['bytes_after_declared_data'],14)
        self.assertFalse(r['sha1_matches'])
        self.assertTrue(r['adler32_matches'])
        self.assertFalse(r['executable_code_verified'])
        with self.assertRaisesRegex(ValueError,'checksum'):
            dex_classes(data)

    def test_resource_strings(self):
        for utf8 in (True,False):
            data=resources(['FW FOTA Succeed. Please continue to upgrade the file system.',
                            'Bluetooth','Agent firmware','Agent firmware'],utf8)
            self.assertEqual(resource_hints(data),['Agent firmware','FW FOTA Succeed. Please continue to upgrade the file system.'])

    def test_invalid_bounds(self):
        data=bytearray(resources(['Firmware update']))
        struct.pack_into('<I',data,40,0xffffffff)
        with self.assertRaises(ValueError):
            resource_hints(data)

    def test_apk_asset_protection_markers(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'protected.apk'
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('AndroidManifest.xml',b'fixture')
                z.writestr('classes.dex',protected_fixture())
                z.writestr('assets/libjiagu.so',b'fixture')
                z.writestr('assets/.jgapp',b'fixture')
                z.writestr('resources.arsc',resources(['Firmware update']))
            r=survey(p)
            self.assertEqual(r['protection_marker_paths'],['assets/.jgapp','assets/libjiagu.so'])
            self.assertEqual(r['resource_text_hints'],['Firmware update'])
            self.assertFalse(r['protected_code_inspected'])
            self.assertFalse(r['flash_allowed'])
