import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from airreps.telemetry import REQUEST, ACK, decode_battery, read_battery
from airreps.guarded_backup import recoverable
from tests.test_v03 import FakeClient
from airreps.sector_backup import capture, save, SIZE
from tests.test_sector_backup import fake
from airreps.range_backup import BLOCKS, reference, save_block
from airreps.backup_audit import audit

class NextTests(unittest.IsolatedAsyncioTestCase):
    def test_disconnect(self):
        class BleakError(Exception): pass
        with patch.dict(sys.modules,{'bleak':types.ModuleType('bleak'),'bleak.exc':types.SimpleNamespace(BleakError=BleakError)}):
            self.assertTrue(recoverable(BleakError('disconnected')))
            self.assertFalse(recoverable(BleakError('invalid handle')))
            self.assertFalse(recoverable(ValueError('disconnected')))
    def test_battery_parser(self):
        self.assertEqual(decode_battery(bytes.fromhex('055d0500d60c000064')),100)
        for h in ('055d0500d60c000065','055d0500d60c000164','055d0500d60c010064','055d0500d60c0000'):
            with self.assertRaises(ValueError): decode_battery(bytes.fromhex(h))
    async def test_battery_ack(self):
        r=bytes.fromhex('055d0500d60c00004b')
        c=FakeClient({REQUEST:r+ACK+r})
        self.assertEqual(await read_battery(c,.5),75)
        self.assertEqual(c.writes,[REQUEST]); self.assertTrue(c.stopped)
    async def test_battery_missing_ack(self):
        c=FakeClient({REQUEST:bytes.fromhex('055d0500d60c000064')})
        with self.assertRaises(TimeoutError): await read_battery(c,.01)
    async def test_partial_audit(self):
        fixtures=Path(os.environ.get('FOTA_FIXTURES','fixtures'))
        l=next(fixtures.rglob('*153_left_FotaPackage.bin'),None); r=next(fixtures.rglob('*153_right_FotaPackage.bin'),None)
        if not l or not r: self.skipTest('Private packages unavailable')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); images,m=await capture(fake(),.5); save(root/'ref',images,m)
            out=root/'backup'; out.mkdir(); refs=reference(root/'ref')
            save_block(out,BLOCKS[0],refs,{'left':bytes(SIZE),'right':bytes(SIZE)})
            result=audit(root/'ref',out,l,r)
            self.assertEqual(result['blocks_verified'],1)
            self.assertEqual(result['bytes_per_side'],8192)
            self.assertFalse(result['target_coverage_complete']); self.assertFalse(result['flash_allowed'])
            self.assertEqual(result['sections']['left'][0]['missing_blocks'],0)
            self.assertEqual(result['sections']['left'][1]['verified_bytes'],4096)
            (out/f'{BLOCKS[0]:06x}'/'left.bin').write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'Checkpoint data'): audit(root/'ref',out,l,r)
