import asyncio
import signal
import tempfile
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch

from airreps.shutdown import StopRequest
from airreps.range_backup import run, BLOCKS, SIZE
from airreps.guarded_backup import resume


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_signal_restores_previous_handler(self):
        stop = StopRequest()
        before = signal.getsignal(signal.SIGINT)
        with stop.signals():
            handler = signal.getsignal(signal.SIGINT)
            handler(signal.SIGINT,None)
            self.assertTrue(stop.requested)
            await stop.wait(30)
        self.assertIs(signal.getsignal(signal.SIGINT),before)

    async def test_stop_during_group_finishes_all_verification(self):
        stop = StopRequest()
        pair = (('left','right'),('31.6.505.23',)*2)
        calls = 0
        async def read(*args,**kwargs):
            nonlocal calls
            calls += 1
            if calls == 5:
                stop.request()
            return bytes(len(kwargs['addresses'])*256)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch('airreps.range_backup.read_pass',new=AsyncMock(side_effect=read)),patch('airreps.range_backup.identities',new=AsyncMock(return_value=pair)),patch('airreps.range_backup.bind',new=AsyncMock(return_value=pair)) as bind:
                result=await run(None,1,root,{},9,initial=pair,fast_read=True,batch_blocks=4,stop=stop)
            self.assertEqual(result['new_blocks'],5)
            self.assertEqual(calls,8)
            self.assertEqual(bind.await_count,2)
            self.assertEqual(len(list(root.iterdir())),5)

    async def test_stop_does_not_publish_invalid_group(self):
        stop=StopRequest()
        pair=(('left','right'),('31.6.505.23',)*2)
        async def read(*args,**kwargs):
            stop.request()
            return bytes(SIZE)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch('airreps.range_backup.read_pass',new=AsyncMock(side_effect=read)),patch('airreps.range_backup.identities',new=AsyncMock(return_value=pair)),patch('airreps.range_backup.bind',new=AsyncMock(side_effect=ValueError('changed'))):
                with self.assertRaisesRegex(ValueError,'changed'):
                    await run(None,1,root,{},4,initial=pair,fast_read=True,batch_blocks=4,stop=stop)
            self.assertEqual(list(root.iterdir()),[])

    async def test_requested_stop_never_reconnects(self):
        stop=StopRequest()
        async def interrupted(*args,**kwargs):
            stop.request()
            raise TimeoutError('link lost')
        with tempfile.TemporaryDirectory() as d:
            with patch('airreps.guarded_backup.probe',new=AsyncMock(side_effect=interrupted)) as probe:
                result=await resume('abc',1,Path(d),{},4,3,stop=stop)
            self.assertTrue(result['paused'])
            self.assertEqual(result['blocks_verified'],0)
            self.assertEqual(probe.await_count,1)

    async def test_already_requested_never_connects(self):
        stop=StopRequest(); stop.request()
        with tempfile.TemporaryDirectory() as d:
            with patch('airreps.guarded_backup.probe',new=AsyncMock()) as probe:
                result=await resume('abc',1,Path(d),{},4,3,stop=stop)
            self.assertTrue(result['paused'])
            probe.assert_not_awaited()

    async def test_retry_delay_wakes(self):
        stop=StopRequest()
        task=asyncio.create_task(stop.wait(30))
        await asyncio.sleep(0)
        stop.request()
        await asyncio.wait_for(task,.5)
