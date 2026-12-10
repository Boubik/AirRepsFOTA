import unittest
from unittest.mock import AsyncMock, patch

from airreps.sector_backup import identities, NAMES
from airreps.airreps_fota import decode_query, session, QUERIES
from tests.test_hardware_trace import RESPONSES
from tests.test_v03 import FakeClient


class DiagnosticErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_partner_status_is_not_a_timeout(self):
        with patch('airreps.sector_backup.session', new=AsyncMock(return_value={
                'build': {}, 'identity': {}, 'identity_partner': {
                    'error': 'ValueError: TWS query returned nonzero status: 0x01'}})):
            with self.assertRaisesRegex(ValueError, 'identity_partner.*0x01'):
                await identities(None, 1)

    async def test_timeout_names_query(self):
        result = {name: {} for name in NAMES}
        result['version_partner'] = {'error': 'TimeoutError: '}
        with patch('airreps.sector_backup.session', new=AsyncMock(return_value=result)):
            with self.assertRaisesRegex(TimeoutError, 'version_partner'):
                await identities(None, 1)

    async def test_missing_query_names_first_gap(self):
        with patch('airreps.sector_backup.session', new=AsyncMock(return_value={'build': {}})):
            with self.assertRaisesRegex(ValueError, 'missing query: identity'):
                await identities(None, 1)

    async def test_reply_error_visible_without_verbose(self):
        raw = {QUERIES[k]: bytes.fromhex(''.join(v)) for k,v in RESPONSES.items()}
        frame = bytearray(raw[QUERIES['identity']])
        frame[6] = 1
        raw[QUERIES['identity']] = bytes(frame)
        c = FakeClient(raw)
        with self.assertLogs('airreps', level='WARNING') as logs:
            with self.assertRaisesRegex(ValueError, 'identity.*0x01'):
                await identities(c, .5)
        self.assertTrue(any('Diagnostic identity failed' in line for line in logs.output))
        self.assertEqual(c.writes, [QUERIES['build'], QUERIES['identity']])
