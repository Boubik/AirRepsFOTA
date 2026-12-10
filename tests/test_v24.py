import os
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch
from airreps.fota_info import collect_with_reconnect, new_report
from airreps.sector_backup import RelayReadinessError
from airreps.firmware_check import check, HASHES


class ReconnectTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_uses_readiness_and_discards_partial_data(self):
        report = new_report()
        initial = (('right','left'),('31.6.505.23',)*2)
        async def run_probe(address, timeout, attempts, *, verifier):
            return await verifier(None, timeout)
        async def collect(client, timeout, refs, r, *, initial=None):
            self.assertNotIn('old_partial', r)
            self.assertEqual(initial, (('right','left'),('31.6.505.23',)*2))
            r.update(information_complete=True, reference_binding_verified=True)
            return r
        async def ready(*args):
            if report['reconnects'] == 0:
                report['old_partial'] = True
                raise RelayReadinessError('0xff')
            return dict(agent=initial[0][0], partner=initial[0][1],version=initial[1][0])
        with patch('airreps.fota_info.probe',side_effect=run_probe) as probe, patch('airreps.fota_info.readiness',side_effect=ready), patch('airreps.fota_info.collect',side_effect=collect) as collect_mock, patch('airreps.fota_info.asyncio.sleep',new=AsyncMock()):
            r=await collect_with_reconnect('abc',1,{},report)
        self.assertEqual(probe.await_count,2)
        self.assertEqual(collect_mock.await_count,1)
        self.assertEqual(r['reconnects'],1)
        self.assertIn('0xff',r['prior_transport_errors'][0])
        self.assertFalse(r['flash_allowed'])

    async def test_integrity_error_stops(self):
        r=new_report()
        with patch('airreps.fota_info.probe',side_effect=ValueError('wrong identity')) as p:
            with self.assertRaisesRegex(ValueError,'wrong identity'):
                await collect_with_reconnect('abc',1,{},r)
        self.assertEqual(p.await_count,1); self.assertFalse(r['reference_binding_verified'])

    async def test_bounded_retry(self):
        r=new_report()
        with patch('airreps.fota_info.probe',side_effect=TimeoutError('read')) as p, patch('airreps.fota_info.asyncio.sleep',new=AsyncMock()) as sleep:
            with self.assertRaises(TimeoutError): await collect_with_reconnect('abc',1,{},r,2)
        self.assertEqual(p.await_count,3)
        self.assertEqual([c.args[0] for c in sleep.await_args_list],[5,10])
        self.assertFalse(r['information_complete'])


class CatalogTests(unittest.TestCase):
    def test_real_packages(self):
        fixtures=Path(os.environ.get('FOTA_FIXTURES','fixtures'))
        for v in ('153','190'):
            left=next(fixtures.rglob('*'+v+'_left_FotaPackage.bin'),None)
            right=next(fixtures.rglob('*'+v+'_right_FotaPackage.bin'),None)
            if not left or not right: self.skipTest('Private firmware packages unavailable')
            r=check(left,right)
            self.assertTrue(r['catalog_hashes_match']); self.assertFalse(r['vendor_authenticity_verified']); self.assertFalse(r['flash_allowed'])

    def test_catalog_mismatch_stops(self):
        v='V310.6.505.153'
        p={s:dict(filename_version=v,sha256=HASHES[v][s]) for s in ('left','right')}
        p['right']['sha256']='0'*64
        with patch('airreps.firmware_check.pair',return_value=p):
            with self.assertRaisesRegex(ValueError,'right package differs'): check(None,None)

    def test_complete_audit_does_not_authorize(self):
        v='V310.6.505.153'
        p={s:dict(filename_version=v,sha256=HASHES[v][s]) for s in ('left','right')}
        with patch('airreps.firmware_check.pair',return_value=p), patch('airreps.firmware_check.audit',return_value={'target_coverage_complete':True}):
            r=check(None,None,refdir='ref',root='out')
        self.assertTrue(r['target_coverage_complete']); self.assertFalse(r['recovery_verified']); self.assertFalse(r['flash_allowed'])
