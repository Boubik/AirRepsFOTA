import tempfile
from pathlib import Path
import types
import unittest
from unittest.mock import AsyncMock, patch
import wave
from airreps.audio_keepalive import make_audio, audio_keepalive
from airreps.sector_backup import ADDRESSES, PAGE, request, read_pass, decode
from tests.test_sector_backup import fake, frame, ACK
from airreps.read_benchmark import benchmark

class BenchmarkTests(unittest.IsolatedAsyncioTestCase):
    def test_bounds(self):
        for addr,pages,pilot in [(0x14f00,2,False),(0x14000,3,False),(0x15000,2,True)]:
            with self.assertRaises(ValueError): request(addr,False,pages=pages,pilot=pilot)
        self.assertEqual(request(0x14000,False,pages=4).hex(),'055a08000304000400400100')
    async def test_chunked(self):
        c=fake()
        expected=b''.join(frame(a,False)[14:] for a in ADDRESSES)
        for p in (2,4,8,16):
            for j in range(0,len(ADDRESSES),p):
                a=ADDRESSES[j]; c.replies[request(a,False,pages=p)]=frame(a,False,expected[j*PAGE:(j+p)*PAGE])
            self.assertEqual(await read_pass(c,.5,False,chunk_pages=p),expected)
    async def test_partner_and_wrong_size(self):
        c=fake(); a=ADDRESSES[0]; req=request(a,True,pages=2)
        c.replies[req]=ACK+frame(a,True,b'x'*512)
        self.assertEqual(await read_pass(c,.5,True,addresses=ADDRESSES[:2],chunk_pages=2),b'x'*512)
        c.replies[req]=ACK+frame(a,True,b'x'*256)
        with self.assertRaises(TimeoutError): await read_pass(c,.01,True,addresses=ADDRESSES[:2],chunk_pages=2)
    async def test_benchmark_aborts_mismatch(self):
        results=[]; pair=(('left','right'),('31.6.505.23',)*2)
        with patch('airreps.read_benchmark.readiness',new=AsyncMock(return_value={'agent':'left','partner':'right','version':'31.6.505.23'})),patch('airreps.read_benchmark.bind',new=AsyncMock(return_value=pair)),patch('airreps.read_benchmark.read_pass',new=AsyncMock(side_effect=[b'a'*4096,b'a'*4096,b'b'*4096,b'b'*4096,b'x'*4096])) as read:
            with self.assertRaisesRegex(ValueError,'differs'): await benchmark(None,1,{}, {'left':b'a'*4096,'right':b'b'*4096},[1,2,4],results)
            self.assertEqual(len(results),2); self.assertEqual(read.await_count,5)
    def test_audio(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.wav'; make_audio(p)
            with wave.open(str(p),'rb') as f:
                self.assertEqual(f.getnframes(),44100*30)
                self.assertEqual(f.getsampwidth(),2)
        with audio_keepalive(False): pass
        with patch('airreps.audio_keepalive.sys.platform','linux'):
            with self.assertRaises(ValueError):
                with audio_keepalive(True): pass
    async def test_binding_rejects_wrong_roles_before_read(self):
        from airreps.range_backup import bind
        pair=(('left','right'),('31.6.505.23',)*2)
        with patch('airreps.range_backup.identities',new=AsyncMock(return_value=(('right','left'),pair[1]))),patch('airreps.range_backup.read_pass',new=AsyncMock()) as read:
            with self.assertRaisesRegex(ValueError,'Identity changed before binding'):
                await bind(None,1,{},expected=pair)
            read.assert_not_awaited()
