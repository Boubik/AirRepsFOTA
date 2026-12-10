import tempfile
from pathlib import Path
import unittest
from airreps.range_backup import run, reference, TARGET_BLOCKS, save_block
from airreps.sector_backup import request, read_pass, capture, save, PAGE, SIZE, ACK
from tests.test_sector_backup import fake, frame


def populate(c, start, *, bad=False):
    for partner in (False, True):
        addresses = range(start, start+SIZE, PAGE)
        frames = []
        for a in addresses:
            f = frame(a, partner)
            c.replies[request(a,partner,pilot=True,extended=True)] = (ACK if partner else b'')+f
            frames.append(f)
        if bad and partner:
            frames[-1] = frame(start+SIZE-PAGE,partner,b'x'*PAGE)
        c.replies[request(start,partner,pilot=True,extended=True,pages=16,fast=True)] = (ACK if partner else b'')+b''.join(frames)


class FastReadTests(unittest.IsolatedAsyncioTestCase):
    def test_bounds(self):
        for addr in (0x15001,0x15100,0x163000,0x242000,0x244000):
            with self.assertRaises(ValueError): request(addr,False,pilot=True,extended=True,pages=16,fast=True)
        with self.assertRaises(ValueError): request(0x15000,False,pilot=True,pages=16)
        with self.assertRaises(ValueError): request(0x15000,False,pilot=True,pages=2,fast=True)
        self.assertEqual(request(0x19b000,False,pilot=True,extended=True,pages=16,fast=True).hex(),'055a08000304001000b01900')

    async def test_resume_crosscheck_then_fast(self):
        c=fake(); a,b=TARGET_BLOCKS[16:18]
        populate(c,a); populate(c,b)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); images,m=await capture(c,.5); save(root/'ref',images,m)
            refs=reference(root/'ref'); out=root/'backup'; out.mkdir()
            for start in TARGET_BLOCKS[:16]: save_block(out,start,refs,{'left':bytes(SIZE),'right':bytes(SIZE)})
            result=await run(c,.5,out,refs,2,extended=True,fast_read=True)
            self.assertEqual(result['blocks_verified'],18)
            for p in (False,True):
                self.assertEqual(c.writes.count(request(a,p,pilot=True,extended=True)),1)
                self.assertEqual(c.writes.count(request(a,p,pilot=True,extended=True,pages=16,fast=True)),1)
                self.assertEqual(c.writes.count(request(b,p,pilot=True,extended=True)),0)
                self.assertEqual(c.writes.count(request(b,p,pilot=True,extended=True,pages=16,fast=True)),2)
            self.assertFalse(result['flash_allowed'])

    async def test_crosscheck_mismatch_not_saved(self):
        c=fake(); start=TARGET_BLOCKS[0]; populate(c,start,bad=True)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); images,m=await capture(c,.5); save(root/'ref',images,m)
            out=root/'backup'; out.mkdir()
            with self.assertRaisesRegex(ValueError,'Repeated block reads differ'):
                await run(c,.5,out,reference(root/'ref'),1,extended=True,fast_read=True)
            self.assertEqual(list(out.iterdir()),[])
