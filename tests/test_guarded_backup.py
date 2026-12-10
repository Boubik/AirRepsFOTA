import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch
from airreps.guarded_backup import guard, resume, recoverable
from airreps.range_backup import BLOCKS, save_block, SIZE


class GuardTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.name == 'posix', 'POSIX locking only')
    def test_lock(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'out'
            with guard(root):
                with self.assertRaisesRegex(ValueError,'Another'): 
                    with guard(root): pass
            with guard(root): pass

    def test_unsupported_platform(self):
        with patch('airreps.guarded_backup.os.name', 'nt'):
            with self.assertRaisesRegex(ValueError, 'requires macOS/Linux'):
                with guard(None): pass

    def test_retry_classification(self):
        self.assertTrue(recoverable(TimeoutError()))
        self.assertTrue(recoverable(ConnectionError()))
        self.assertFalse(recoverable(ValueError('bad digest')))
        self.assertFalse(recoverable(OSError('disk full')))

    async def test_resume_limit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); refs={'left':'l','right':'r'}; calls=[]
            async def fake(*args,**kwargs):
                calls.append(1)
                save_block(root,BLOCKS[len(calls)-1],refs,{'left':bytes(SIZE),'right':bytes(SIZE)})
                if len(calls)==1: raise TimeoutError()
            with patch('airreps.guarded_backup.probe',side_effect=fake), patch('airreps.guarded_backup.asyncio.sleep',new=AsyncMock()):
                r=await resume('x',1,root,refs,2,3)
            self.assertEqual(r['new_blocks'],2)
            self.assertEqual(r['reconnects'],1)
            self.assertEqual(len(calls),2)

    async def test_fatal_no_retry(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('airreps.guarded_backup.probe',side_effect=ValueError('wrong identity')) as mock:
                with self.assertRaisesRegex(ValueError,'wrong identity'):
                    await resume('x',1,Path(d),{},1,3)
                self.assertEqual(mock.call_count,1)

    async def test_budget(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('airreps.guarded_backup.probe',side_effect=TimeoutError()) as mock, patch('airreps.guarded_backup.asyncio.sleep',new=AsyncMock()):
                with self.assertRaises(TimeoutError): await resume('x',1,Path(d),{},1,2)
                self.assertEqual(mock.call_count,3)
                self.assertTrue(all(c.args[2] == 3 for c in mock.call_args_list))
