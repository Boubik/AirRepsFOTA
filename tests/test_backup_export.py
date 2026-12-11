import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from airreps.backup_export import export_sections
from airreps.range_backup import SIZE, save_block


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)
        self.ref=self.base/'ref'; self.ref.mkdir()
        self.root=self.base/'blocks'; self.root.mkdir()
        self.dest=self.base/'original.zip'
        self.refs={}; sides={}
        self.report={'catalog_hashes_match':True,'target':'V310.6.505.153',
                     'package_sha256':{'left':'a'*64,'right':'b'*64},
                     'backup_audit':{'target_coverage_complete':True,'blocks_verified':1,'sections':{}}}
        for i,side in enumerate(('left','right')):
            first=bytes([i+1])*SIZE
            second=bytes([i+3])*SIZE
            (self.ref/f'{side}-0x14000.bin').write_bytes(first)
            self.refs[side]=digest(first[0x800:0x900])
            sides[side]={'sha256':digest(first)}
            self.report['backup_audit']['sections'][side]=[
                dict(start=hex(a),length=SIZE,missing_blocks=0,verified_bytes=SIZE,backup_sha256=digest(data))
                for a,data in ((0x14000,first),(0x15000,second))]
        (self.ref/'manifest.json').write_text(json.dumps({'sides':sides}))
        save_block(self.root,0x15000,self.refs,{'left':b'\x03'*SIZE,'right':b'\x04'*SIZE})

    def export(self):
        with patch('airreps.backup_export.TARGET_BLOCKS',(0x15000,)),patch('airreps.backup_export.reference',return_value=self.refs):
            return export_sections(self.dest,self.ref,self.root,self.report)

    def test_verified_export(self):
        r=self.export()
        self.assertTrue(r['archive_verified']); self.assertFalse(r['recovery_verified'])
        self.assertEqual(r['sha256'],digest(self.dest.read_bytes()))
        with zipfile.ZipFile(self.dest) as z:
            m=json.loads(z.read('manifest.json'))
            self.assertEqual(len(m['sections']),4)
            self.assertFalse(m['flash_allowed'])
            for s in m['sections']:
                self.assertEqual(digest(z.read(s['path'])),s['sha256'])
        with self.assertRaisesRegex(ValueError,'destination must be new'):
            self.export()

    def test_incomplete(self):
        self.report['backup_audit']['target_coverage_complete']=False
        with self.assertRaisesRegex(ValueError,'Complete verified'):
            self.export()
        self.assertFalse(self.dest.exists())

    def test_changed_data(self):
        (self.root/'015000'/'left.bin').write_bytes(b'x'*SIZE)
        with self.assertRaisesRegex(ValueError,'Checkpoint data mismatch'):
            self.export()
        self.assertFalse(self.dest.exists())

    def test_audit_hash_mismatch(self):
        self.report['backup_audit']['sections']['right'][1]['backup_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'Section differs'):
            self.export()
        self.assertFalse(self.dest.exists())
