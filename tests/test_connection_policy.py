import sys
import types
import unittest
from unittest.mock import AsyncMock, patch
from airreps.flash_probe import probe, SERVICE


class ConnectionPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_full_scoped(self):
        calls = []
        scans = []
        class Conn:
            def __init__(self, device, **kwargs): calls.append(kwargs)
            async def __aenter__(self):
                if len(calls) < 3: raise TimeoutError('connect')
                return self
            async def __aexit__(self, *args): pass
        class Scan:
            @staticmethod
            async def find_device_by_address(address, **kwargs):
                scans.append((address, kwargs))
                return types.SimpleNamespace(address=address)
        verifier = AsyncMock(return_value='ok')
        with patch.dict(sys.modules, {'bleak':types.SimpleNamespace(BleakClient=Conn, BleakScanner=Scan)}), patch('airreps.flash_probe.asyncio.sleep', new=AsyncMock()):
            self.assertEqual(await probe('abc',1,3,verifier=verifier), 'ok')
        self.assertEqual([c.get('services') for c in calls], [[SERVICE],None,[SERVICE]])
        verifier.assert_awaited_once()
        self.assertEqual(scans, [('abc', {'timeout':10})]*3)
        self.assertEqual([c['timeout'] for c in calls], [12,20,30])


    async def test_missing_target_does_not_connect(self):
        scan = AsyncMock(return_value=None)
        verifier = AsyncMock()
        class Conn:
            def __init__(self, *args, **kwargs):
                raise AssertionError('must not connect without selected target')
        with patch.dict(sys.modules, {'bleak':types.SimpleNamespace(
                BleakClient=Conn, BleakScanner=types.SimpleNamespace(find_device_by_address=scan))}), patch('airreps.flash_probe.asyncio.sleep',new=AsyncMock()):
            with self.assertRaisesRegex(ConnectionError, 'Target not found'):
                await probe('abc',1,3,verifier=verifier)
        self.assertEqual(scan.await_count,3)
        verifier.assert_not_awaited()
