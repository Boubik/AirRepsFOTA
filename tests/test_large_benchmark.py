import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from airreps import guarded_backup
from airreps.range_backup import save_block, SIZE
from airreps.read_benchmark import expected_window, benchmark
from airreps.sector_backup import LARGE_ADDRESSES, PAGE, request, read_pass, ACK
from tests.test_sector_backup import fake, frame


class LargeBenchmarkTests(unittest.IsolatedAsyncioTestCase):
    def test_window_bounds(self):
        for addr, count in ((0x14000,32),(0x1c000,32),(0x15000,255),(0x15001,32)):
            with self.assertRaises(ValueError):
                request(addr,False,pilot=True,pages=count,large=True)
        with self.assertRaises(ValueError): request(0x15000,False,pilot=True,pages=32)
        with self.assertRaises(ValueError): request(0x15000,False,pilot=True,pages=32,large=True,extended=True)
        self.assertEqual(request(0x15000,False,pilot=True,pages=128,large=True).hex(),'055a08000304008000500100')

    async def test_128_split_frames(self):
        for partner in (False,True):
            c=fake()
            frames=b''.join(frame(a,partner) for a in LARGE_ADDRESSES)
            c.replies[request(LARGE_ADDRESSES[0],partner,pilot=True,pages=128,large=True)]=(ACK if partner else b'')+frames
            data=await read_pass(c,.5,partner,addresses=LARGE_ADDRESSES,pilot=True,chunk_pages=128,large=True)
            self.assertEqual(data,b''.join(bytes([a//PAGE%256])*PAGE for a in LARGE_ADDRESSES))
            self.assertEqual(len(c.writes),1)

    async def test_combined_and_missing(self):
        c=fake(); a=LARGE_ADDRESSES[0]; req=request(a,False,pilot=True,pages=128,large=True)
        c.replies[req]=frame(a,False,b'x'*32768)
        self.assertEqual(await read_pass(c,.5,False,addresses=LARGE_ADDRESSES,pilot=True,chunk_pages=128,large=True),b'x'*32768)
        c.replies[req]=b''.join(frame(x,False) for x in LARGE_ADDRESSES[:-1])
        with self.assertRaises(TimeoutError):
            await read_pass(c,.01,False,addresses=LARGE_ADDRESSES,pilot=True,chunk_pages=128,large=True)

    def test_local_window_requires_all_valid_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); refs={'left':'l','right':'r'}
            for n,start in enumerate(LARGE_ADDRESSES[::16]):
                save_block(root,start,refs,{'left':bytes([n])*SIZE,'right':bytes([n+1])*SIZE})
            r=expected_window(root,refs)
            self.assertEqual(len(r['left']),32768)
            self.assertEqual(r['left'][-SIZE:],bytes([7])*SIZE)
            (root/f'{LARGE_ADDRESSES[0]:06x}'/'left.bin').write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'Checkpoint data'): expected_window(root,refs)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'Invalid checkpoint'): expected_window(Path(d),refs)

    async def test_large_benchmark_matches_entire_window(self):
        pair=(('left','right'),('31.6.505.23',)*2)
        expected={'left':b'a'*32768,'right':b'b'*32768}; results=[]
        with patch('airreps.read_benchmark.readiness',new=AsyncMock(return_value={'agent':'left','partner':'right','version':'31.6.505.23'})),patch('airreps.read_benchmark.bind',new=AsyncMock(return_value=pair)),patch('airreps.read_benchmark.read_pass',new=AsyncMock(side_effect=[expected['left']]*2+[expected['right']]*2)) as read:
            report=await benchmark(None,1,{},expected,[128],results,addresses=LARGE_ADDRESSES,large=True)
        self.assertTrue(report['benchmark_complete']); self.assertFalse(report['flash_allowed'])
        self.assertEqual(len(results),2)
        self.assertEqual(results[0]['bytes_per_pass'],32768)
        self.assertTrue(all(c.kwargs['large'] for c in read.await_args_list))


class DefaultFastTests(unittest.TestCase):
    def test_cli_defaults_and_opt_out(self):
        args=['guarded_backup.py','--address','abc','--reference','ref','--out','out']
        for flags, expected in (([],True),(['--fast-read'],True),(['--no-fast-read'],False),(['--check-only'],False)):
            resume=AsyncMock(return_value={'flash_allowed':False})
            with patch('sys.argv',args+flags),patch('airreps.guarded_backup.Path.is_file',return_value=True),patch('airreps.guarded_backup.reference',return_value={}),patch('airreps.guarded_backup.guard',return_value=contextlib.nullcontext()),patch('airreps.guarded_backup.resume',new=resume),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(guarded_backup.main(),0)
            self.assertEqual(resume.await_args.kwargs['fast_read'],expected)
            self.assertEqual(resume.await_args.kwargs['batch_blocks'],4 if expected else 1)
