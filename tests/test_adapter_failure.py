"""Typed adapter failure must never consume the device connection retry budget."""
import sys
from types import SimpleNamespace
from enum import Enum
import unittest
from unittest.mock import AsyncMock,patch

from airreps.devices import bluetooth_unavailable
from airreps.flash_probe import probe as flash_probe
from airreps.airreps_fota import probe as basic_probe
from airreps.guarded_backup import recoverable


class Reason(Enum):
    POWERED_OFF=3


class FakeUnavailable(Exception):
    pass


class AdapterFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_both_probes_stop_after_one_powered_off_scan(self):
        error=FakeUnavailable('Bluetooth device is turned off',Reason.POWERED_OFF)
        for probe in (flash_probe,basic_probe):
            scan=AsyncMock(side_effect=error)
            fake=SimpleNamespace(BleakScanner=SimpleNamespace(find_device_by_address=scan,discover=scan),
                                 BleakClient=AsyncMock())
            with patch.dict(sys.modules,{'bleak':fake,'bleak.exc':SimpleNamespace(BleakBluetoothNotAvailableError=FakeUnavailable)}):
                with self.assertLogs(level='ERROR') as logs:
                    with self.assertRaises(FakeUnavailable):
                        if probe is flash_probe:
                            await probe('test',1,3)
                        else:
                            await probe('test',attempts=3)
                self.assertIn('Enable Bluetooth',' '.join(logs.output))
                self.assertFalse(recoverable(error))
                self.assertTrue(bluetooth_unavailable(error))
                self.assertFalse(bluetooth_unavailable(RuntimeError('Bluetooth device is turned off')))
                self.assertEqual(scan.await_count,1)
                fake.BleakClient.assert_not_called()
