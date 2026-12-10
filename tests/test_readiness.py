import tempfile
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch

from airreps.airreps_fota import QUERIES, session
from airreps.sector_backup import identities, RelayReadinessError
from airreps.guarded_backup import recoverable, readiness, resume
from tests.test_hardware_trace import RESPONSES
from tests.test_v03 import FakeClient


def client(ack):
    replies = {QUERIES[k]: bytes.fromhex(''.join(v)) for k,v in RESPONSES.items()}
    replies[QUERIES['identity_partner']] = bytes.fromhex(ack)
    return FakeClient(replies)


class ReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_observed_nack(self):
        c = client('055b0300010dff')
        with self.assertRaises(RelayReadinessError) as e:
            await identities(c,.5)
        self.assertTrue(recoverable(e.exception))
        self.assertEqual(c.writes,[QUERIES[n] for n in ('build','identity','identity_partner')])

    async def test_other_nacks_fatal(self):
        for ack in ('055b0300010d01','055b0400010dff00'):
            with self.assertRaises(ValueError) as e:
                await identities(client(ack),.5)
            self.assertFalse(recoverable(e.exception))

    async def test_stability(self):
        pair=(('left','right'),('31.6.505.23',)*2)
        with patch('airreps.guarded_backup.bind', new=AsyncMock(return_value=pair)) as bind, patch('airreps.guarded_backup.asyncio.sleep',new=AsyncMock()):
            r=await readiness(None,1,{})
            self.assertTrue(r['readiness_verified']); self.assertFalse(r['flash_allowed'])
            self.assertEqual(bind.await_count,2)
        with patch('airreps.guarded_backup.bind', new=AsyncMock(side_effect=[pair,(('right','left'),pair[1])])), patch('airreps.guarded_backup.asyncio.sleep',new=AsyncMock()):
            with self.assertRaisesRegex(ValueError,'Roles changed'): await readiness(None,1,{})

    async def test_check_only_reconnect(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            async def good(address,timeout,attempts,*,verifier):
                return await verifier(None,timeout)
            with patch('airreps.guarded_backup.probe',side_effect=[RelayReadinessError('0xff'), {'readiness_verified':True,'flash_allowed':False}]) as p, patch('airreps.guarded_backup.asyncio.sleep',new=AsyncMock()), patch('airreps.guarded_backup.run',new=AsyncMock()) as run:
                r=await resume('x',1,root,{},1,3,check_only=True)
                self.assertEqual(r['reconnects'],1); self.assertEqual(r['new_blocks'],0)
                self.assertEqual(p.call_count,2); run.assert_not_awaited()
                self.assertEqual(list(root.iterdir()),[])
