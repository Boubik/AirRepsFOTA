import sys
import types
import unittest
from unittest.mock import AsyncMock, patch
from flash_probe import probe, SERVICE


class ConnectionPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_full_scoped(self):
        calls = []
        class Conn:
            def __init__(self, device, **kwargs): calls.append(kwargs)
            async def __aenter__(self):
                if len(calls) < 3: raise TimeoutError('connect')
                return self
            async def __aexit__(self, *args): pass
        class Scan:
            @staticmethod
            async def discover(**kwargs):
                return [types.SimpleNamespace(address='abc')]
        verifier = AsyncMock(return_value='ok')
        with patch.dict(sys.modules, {'bleak':types.SimpleNamespace(BleakClient=Conn, BleakScanner=Scan)}), patch('flash_probe.asyncio.sleep', new=AsyncMock()):
            self.assertEqual(await probe('abc',1,3,verifier=verifier), 'ok')
        self.assertEqual([c.get('services') for c in calls], [[SERVICE],None,[SERVICE]])
        verifier.assert_awaited_once()
