import tempfile
from pathlib import Path
import unittest
from airreps.range_backup import BLOCKS, digest, reference, run, check_block
from airreps.sector_backup import request, capture, save, SIZE, PAGE
from tests.test_sector_backup import fake, frame, ACK

class PilotTests(unittest.IsolatedAsyncioTestCase):
    def test_bounds(self):
        for a in (0x14000,0x25000,0x15001):
            with self.assertRaises(ValueError): request(a,False,pilot=True)
    async def test_resume_and_corruption(self):
        c=fake()
        for a in range(BLOCKS[0],BLOCKS[1]+SIZE,PAGE):
            for p in (False,True): c.replies[request(a,p,pilot=True)]=(ACK if p else b'')+frame(a,p)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); images,m=await capture(c,.5); save(root/'ref',images,m)
            refs=reference(root/'ref'); out=root/'pilot'; out.mkdir()
            r=await run(c,.5,out,refs,1); self.assertEqual(r['blocks_verified'],1)
            self.assertFalse(r['flash_allowed']); self.assertFalse(r['pilot_complete'])
            old=c.writes.count(request(BLOCKS[0],False,pilot=True))
            r=await run(c,.5,out,refs,1); self.assertEqual(r['blocks_verified'],2)
            self.assertEqual(c.writes.count(request(BLOCKS[0],False,pilot=True)),old)
            (out/f'{BLOCKS[0]:06x}'/'left.bin').write_bytes(bytes(SIZE))
            with self.assertRaisesRegex(ValueError,'Checkpoint data'): await run(c,.5,out,refs,1)
    async def test_wrong_reference(self):
        c=fake()
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'Live identity'): await run(c,.5,Path(d),{'left':'x','right':'x'},1)
            self.assertNotIn(request(BLOCKS[0],False,pilot=True),c.writes)
