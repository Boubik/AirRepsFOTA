import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from airreps.airreps_fota import inspect
from airreps.range_backup import BLOCKS, TARGET_BLOCKS, reference, run, save_block, SIZE, check_block
from airreps.sector_backup import PAGE, request, read_pass, capture, save
from tests.test_sector_backup import fake, frame, ACK


class ExtendedTests(unittest.IsolatedAsyncioTestCase):
    def test_plan(self):
        self.assertEqual(len(TARGET_BLOCKS), 501)
        self.assertEqual(TARGET_BLOCKS[:16], BLOCKS)
        self.assertEqual(len(set(TARGET_BLOCKS)), 501)
        for addr in (0x14000, 0x163000, 0x19afff, 0x242000, 0x244000, 0x15001):
            with self.assertRaises(ValueError): request(addr, False, pilot=True, extended=True)
        for addr in (0x25000, 0x19b000, 0x241f00):
            request(addr, True, pilot=True, extended=True)
            with self.assertRaises(ValueError): request(addr, True, pilot=True)

    def test_plan_matches_private_package(self):
        root = Path(os.environ.get('FOTA_FIXTURES', 'fixtures'))
        path = next(root.rglob('*153_left_FotaPackage.bin'), None)
        if not path: self.skipTest('Private package unavailable')
        sections = inspect(path)['sections'][1:]
        self.assertEqual(TARGET_BLOCKS, tuple(a for s in sections for a in range(s['destination'], s['destination']+s['size'], SIZE)))

    async def test_extended_resume(self):
        c = fake()
        start = TARGET_BLOCKS[16]
        for a in range(start, start+SIZE, PAGE):
            for p in (False, True):
                c.replies[request(a,p,pilot=True,extended=True)] = (ACK if p else b'')+frame(a,p)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); images,m = await capture(c,.5); save(root/'ref',images,m)
            refs = reference(root/'ref'); out = root/'pilot'; out.mkdir()
            for a in BLOCKS:
                save_block(out,a,refs,{'left':bytes(SIZE),'right':bytes(SIZE)})
            with self.assertLogs(level='INFO') as logs:
                r = await run(c,.5,out,refs,1,extended=True)
            self.assertEqual(r['blocks_verified'],17)
            self.assertTrue(r['pilot_complete'])
            self.assertFalse(r['target_sections_complete'])
            self.assertFalse(r['flash_allowed'])
            self.assertTrue(any('pass 1/2' in line for line in logs.output))
            self.assertTrue(any('batch ETA' in line for line in logs.output))
            self.assertEqual(c.writes.count(request(start,False,pilot=True,extended=True)),2)

    def test_symlink_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); refs={'left':'l','right':'r'}
            save_block(root,BLOCKS[0],refs,{'left':bytes(SIZE),'right':bytes(SIZE)})
            path=root/f'{BLOCKS[0]:06x}'
            (path/'left.bin').rename(root/'other.bin')
            (path/'left.bin').symlink_to(root/'other.bin')
            with self.assertRaisesRegex(ValueError,'Invalid checkpoint file'): check_block(path,BLOCKS[0],refs)

    async def test_cleanup_does_not_mask_validation_failure(self):
        c=fake(); a=0x15000
        c.replies[request(a,False,pilot=True)] = frame(a+PAGE,False)
        async def failed_stop(rx): raise TimeoutError('cleanup')
        c.stop_notify=failed_stop
        with self.assertRaisesRegex(ValueError,'Address/storage'):
            await read_pass(c,.5,False,addresses=(a,),pilot=True)
