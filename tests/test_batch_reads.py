from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from airreps.range_backup import run, BLOCKS, SIZE, save_block


class BatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_grouped_verification(self):
        pair=(('left','right'),('31.6.505.23',)*2)
        async def read(*args,**kwargs): return bytes(len(kwargs['addresses'])*256)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); refs={'left':'l','right':'r'}
            save_block(root,BLOCKS[3],refs,{'left':bytes(SIZE),'right':bytes(SIZE)})
            with patch('airreps.range_backup.read_pass',new=AsyncMock(side_effect=read)) as reads,patch('airreps.range_backup.identities',new=AsyncMock(return_value=pair)),patch('airreps.range_backup.bind',new=AsyncMock(return_value=pair)) as bind:
                result=await run(None,1,root,refs,5,initial=pair,fast_read=True,batch_blocks=4)
            self.assertEqual(result['new_blocks'],5)
            self.assertEqual([len(c.kwargs['addresses']) for c in reads.await_args_list],[16]*4+[32]*4+[32]*4)
            self.assertEqual(bind.await_count,3)
            self.assertEqual(len(list(root.iterdir())),6)

    async def test_failed_group_not_saved(self):
        pair=(('left','right'),('31.6.505.23',)*2)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); refs={'left':'l','right':'r'}
            replies=[bytes(SIZE)]*4+[bytes(2*SIZE),b'x'*(2*SIZE)]
            with patch('airreps.range_backup.read_pass',new=AsyncMock(side_effect=replies)),patch('airreps.range_backup.identities',new=AsyncMock(return_value=pair)),patch('airreps.range_backup.bind',new=AsyncMock(return_value=pair)):
                with self.assertRaisesRegex(ValueError,'Repeated block reads differ'):
                    await run(None,1,root,refs,3,initial=pair,fast_read=True,batch_blocks=2)
            self.assertEqual([p.name for p in root.iterdir()],[f'{BLOCKS[0]:06x}'])

    async def test_real_parser_group(self):
        from airreps.sector_backup import read_pass, request, PAGE
        from tests.test_sector_backup import fake, frame
        from tests.test_fast_read import populate
        c=fake(); a,b=BLOCKS[:2]
        populate(c,a); populate(c,b)
        addresses=tuple(range(a,b+SIZE,PAGE))
        actual=await read_pass(c,.5,False,addresses=addresses,pilot=True,extended=True,chunk_pages=16,fast=True)
        self.assertEqual(actual,b''.join(frame(x,False)[14:] for x in addresses))
        self.assertEqual(c.writes,[request(x,False,pilot=True,extended=True,pages=16,fast=True) for x in (a,b)])

    async def test_large_timeout_counts_pages(self):
        from airreps.sector_backup import read_pass, request, LARGE_ADDRESSES
        from tests.test_sector_backup import fake, frame
        c=fake(); a=LARGE_ADDRESSES[0]
        c.replies[request(a,False,pilot=True,pages=32,large=True)]=b''.join(frame(x,False) for x in LARGE_ADDRESSES[:16])
        with self.assertRaisesRegex(TimeoutError,'response timed out; validated 16/32 pages'):
            await read_pass(c,.01,False,addresses=LARGE_ADDRESSES[:32],pilot=True,chunk_pages=32,large=True)
        self.assertEqual(len(c.writes),1)

    async def test_binding_failure_does_not_publish_group(self):
        pair=(('left','right'),('31.6.505.23',)*2)
        async def read(*args,**kwargs): return bytes(len(kwargs['addresses'])*256)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); refs={'left':'l','right':'r'}
            with patch('airreps.range_backup.read_pass',new=AsyncMock(side_effect=read)),patch('airreps.range_backup.identities',new=AsyncMock(return_value=pair)),patch('airreps.range_backup.bind',new=AsyncMock(side_effect=[pair,ConnectionError('lost services')])):
                with self.assertRaises(ConnectionError):
                    await run(None,1,root,refs,5,initial=pair,fast_read=True,batch_blocks=4)
            self.assertEqual([p.name for p in root.iterdir()],[f'{BLOCKS[0]:06x}'])

    def test_service_discovery_error_retryable(self):
        import sys
        import types
        from airreps.guarded_backup import recoverable
        class BleakError(Exception): pass
        with patch.dict(sys.modules,{'bleak':types.ModuleType('bleak'),'bleak.exc':types.SimpleNamespace(BleakError=BleakError)}):
            self.assertTrue(recoverable(BleakError('Service Discovery has not been performed yet')))
            self.assertFalse(recoverable(BleakError('Missing RACE service')))
            self.assertFalse(recoverable(ValueError('Service Discovery has not been performed yet')))
