import types
import unittest
from unittest.mock import AsyncMock, patch

from airreps.airreps_fota import QUERIES
from airreps.guarded_backup import readiness, recoverable
from airreps.sector_backup import RelayReadinessError, identities
from tests.test_readiness import client

PAIR = (('left', 'right'), ('31.6.505.23',)*2)


class ReadinessRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_connection_retry(self):
        c = types.SimpleNamespace(is_connected=True)
        with patch('airreps.guarded_backup.bind', new=AsyncMock(side_effect=[RelayReadinessError('0xff'), PAIR, PAIR])) as bind, patch('airreps.guarded_backup.asyncio.sleep', new=AsyncMock()) as sleep:
            result = await readiness(c, 1, {})
        self.assertTrue(result['readiness_verified'])
        self.assertEqual(result['readiness_attempts'], 2)
        self.assertFalse(result['flash_allowed'])
        self.assertEqual(bind.await_count, 3)
        self.assertTrue(all(call.args[0] is c for call in bind.await_args_list))
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [2, 3, 2])

    async def test_retry_limit(self):
        c = types.SimpleNamespace(is_connected=True)
        with patch('airreps.guarded_backup.bind', new=AsyncMock(side_effect=RelayReadinessError('0xff'))) as bind, patch('airreps.guarded_backup.asyncio.sleep', new=AsyncMock()):
            with self.assertRaises(RelayReadinessError):
                await readiness(c, 1, {})
        self.assertEqual(bind.await_count, 3)

    async def test_disconnect_does_not_retry_same_link(self):
        c = types.SimpleNamespace(is_connected=False)
        with patch('airreps.guarded_backup.bind', new=AsyncMock(side_effect=RelayReadinessError('0xff'))) as bind, patch('airreps.guarded_backup.asyncio.sleep', new=AsyncMock()):
            with self.assertRaises(ConnectionError):
                await readiness(c, 1, {})
        self.assertEqual(bind.await_count, 1)

    async def test_other_errors_not_retried(self):
        c = types.SimpleNamespace(is_connected=True)
        for error in (ValueError('wrong identity'), TimeoutError('no reply')):
            with patch('airreps.guarded_backup.bind', new=AsyncMock(side_effect=error)) as bind, patch('airreps.guarded_backup.asyncio.sleep', new=AsyncMock()):
                with self.assertRaises(type(error)):
                    await readiness(c, 1, {})
            self.assertEqual(bind.await_count, 1)

    async def test_second_check_nack_requires_fresh_session(self):
        c = types.SimpleNamespace(is_connected=True)
        with patch('airreps.guarded_backup.bind', new=AsyncMock(side_effect=[PAIR, RelayReadinessError('0xff')])) as bind, patch('airreps.guarded_backup.asyncio.sleep', new=AsyncMock()):
            with self.assertRaises(RelayReadinessError):
                await readiness(c, 1, {})
        self.assertEqual(bind.await_count, 2)

    async def test_failed_cleanup_revokes_retry_permission(self):
        c = client('055b0300010dff')
        c.stop_notify = AsyncMock(side_effect=TimeoutError('cleanup'))
        with self.assertRaisesRegex(ValueError, 'cleanup failed') as error:
            await identities(c, .5)
        self.assertFalse(recoverable(error.exception))
        self.assertEqual(c.writes, [QUERIES[n] for n in ('build','identity','identity_partner')])

    async def test_successful_reply_with_failed_cleanup_is_not_success(self):
        from airreps.airreps_fota import session
        from tests.test_v03 import FakeClient
        c=FakeClient()
        c.stop_notify=AsyncMock(side_effect=TimeoutError('cleanup'))
        with self.assertRaisesRegex(ValueError,'notification cleanup failed') as error:
            await session(c,('build',),.5)
        self.assertFalse(recoverable(error.exception))

    async def test_disconnect_during_cleanup_is_not_success(self):
        from airreps.airreps_fota import session
        from tests.test_v03 import FakeClient
        c=FakeClient()
        async def disconnect(_):
            c.is_connected=False
        c.stop_notify=disconnect
        with self.assertRaisesRegex(ValueError,'disconnected during notification cleanup'):
            await session(c,('build',),.5)

    async def test_primary_error_survives_cleanup_failure(self):
        from airreps.airreps_fota import session
        from tests.test_v03 import FakeClient,frame
        c=FakeClient({QUERIES['build']:frame(QUERIES['build'],b'wrong SDK')})
        c.stop_notify=AsyncMock(side_effect=TimeoutError('cleanup'))
        with self.assertRaisesRegex(RuntimeError,'Build reply failed'):
            await session(c,('build',),.5)

    async def test_partial_timeout_retains_error_and_records_cleanup_failure(self):
        from airreps.airreps_fota import session
        from tests.test_v03 import FakeClient
        c=FakeClient()
        del c.replies[QUERIES['sdk']]
        c.stop_notify=AsyncMock(side_effect=TimeoutError('cleanup'))
        r=await session(c,('build','sdk','partition'),.02)
        self.assertIn('TimeoutError',r['sdk']['error'])
        self.assertIn('cleanup failed',r['sdk']['error'])
        self.assertNotIn('partition',r)
