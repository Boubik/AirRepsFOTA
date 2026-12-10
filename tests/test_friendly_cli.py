import contextlib
import io
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

from airreps.devices import Candidate, choose, scan
from airreps.__main__ import main


class DeviceTests(unittest.IsolatedAsyncioTestCase):
    async def test_scan_prioritizes_but_does_not_filter(self):
        def item(name, address, rssi, services=()):
            return (types.SimpleNamespace(name=name,address=address),types.SimpleNamespace(local_name=None,rssi=rssi,service_uuids=services))
        fake = AsyncMock(return_value={'a':item('Other','a',-10),'b':item('cc ultra','b',-70),'c':item(None,'c',-30)})
        with patch.dict(sys.modules,{'bleak':types.SimpleNamespace(BleakScanner=types.SimpleNamespace(discover=fake))}),contextlib.redirect_stderr(io.StringIO()):
            rows=await scan()
        self.assertEqual([r.address for r in rows],['b','a','c'])
        self.assertTrue(rows[0].likely)
        self.assertEqual(fake.await_args.kwargs,{'timeout':6,'return_adv':True})

    async def test_selection_rescan_and_invalid(self):
        rows=[Candidate('a','Other',-10,False),Candidate('b','cc ultra',-70,True)]
        with patch('airreps.devices.sys.stdin.isatty',return_value=True),patch('airreps.devices.scan',new=AsyncMock(return_value=rows)) as scanner,patch('builtins.input',side_effect=['99','r','2']),contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(await choose(),'b')
        self.assertEqual(scanner.await_count,3)

    async def test_explicit_address_bypasses_scan_and_noninteractive_fails(self):
        with patch('airreps.devices.scan',new=AsyncMock()) as scanner,patch('airreps.devices.sys.stdin.isatty',return_value=False):
            self.assertEqual(await choose('explicit'),'explicit')
            with self.assertRaisesRegex(ValueError,'No interactive terminal'): await choose()
        scanner.assert_not_awaited()

    async def test_cancel(self):
        with patch('airreps.devices.sys.stdin.isatty',return_value=True),patch('airreps.devices.scan',new=AsyncMock(return_value=[])),patch('builtins.input',return_value='q'),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt): await choose()


class LauncherTests(unittest.TestCase):
    def test_backup_defaults(self):
        def check():
            self.assertIn('--target-sections',sys.argv)
            self.assertEqual(sys.argv[sys.argv.index('--limit-blocks')+1],'501')
            return 0
        with patch('sys.argv',['airreps','backup']),patch('airreps.guarded_backup.main',side_effect=check):
            self.assertEqual(main(),0)

    def test_help_no_device_selection(self):
        with patch('sys.argv',['airreps','probe','--help']),patch('airreps.__main__.choose',new=AsyncMock()) as selector,contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as e: main()
            self.assertEqual(e.exception.code,0)
        selector.assert_not_awaited()
