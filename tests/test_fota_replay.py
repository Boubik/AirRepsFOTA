import hashlib
import os
from pathlib import Path
import unittest

from airreps.fota_replay import confirmation, synthetic_reply, replay, FAULTS
from airreps.workspace_status import START


class ReplayTests(unittest.TestCase):
    def test_exact_synthetic_confirmation(self):
        self.assertEqual(synthetic_reply(START),[bytes.fromhex('055b0900020400000100402400')])
        for partner in (False,True):
            self.assertTrue(confirmation(synthetic_reply(START,partner=partner),START,partner=partner))

    def test_address_count_route_and_length(self):
        for partner in (False,True):
            with self.assertRaises(ValueError):
                confirmation(synthetic_reply(START+256,partner=partner),START,partner=partner)
            with self.assertRaises(ValueError):
                confirmation(synthetic_reply(START,partner=not partner),START,partner=partner)
            r=synthetic_reply(START,partner=partner)
            for bad in (r[:-1],r+[r[-1]],r[:-1]+[r[-1][:-1]]):
                with self.assertRaises(ValueError):
                    confirmation(bad,START,partner=partner)

    def test_unknown_status_is_not_success(self):
        for partner in (False,True):
            for status in (0xd1,0xff):
                with self.assertRaisesRegex(ValueError,'Unaccepted program status'):
                    confirmation(synthetic_reply(START,partner=partner,status=status),START,partner=partner)

    def test_all_faults_stop_without_retry(self):
        data=b'x'*4097
        for partner in (False,True):
            for fault in FAULTS:
                r=replay(data,partner=partner,fault=fault,
                         fault_at=None if fault=='wrong_readback' else 2)
                self.assertFalse(r['replay_complete'])
                self.assertFalse(r['simulated_readback_verified'])
                self.assertFalse(r['flash_allowed'])
                self.assertEqual(r['automatic_retries'],0)
                if fault!='wrong_readback':
                    self.assertEqual(r['requests_attempted'],2)
                    self.assertEqual(r['confirmed_pages'],1)
                    self.assertTrue(r['ambiguous_page'])

    def test_lost_ack_is_indistinguishable(self):
        p=b'x'*4096
        for partner in (False,True):
            self.assertEqual(replay(p,partner=partner,fault='lost_before_apply',fault_at=1),
                             replay(p,partner=partner,fault='lost_after_apply',fault_at=1))

    def test_success_requires_full_readback(self):
        data=b'x'*256+b'\xff'*256+b'y'
        for partner in (False,True):
            r=replay(data,partner=partner)
            self.assertTrue(r['replay_complete'])
            self.assertTrue(r['simulated_readback_verified'])
            self.assertEqual(r['confirmed_pages'],2)
            self.assertEqual(r['reconstructed_package_sha256'],hashlib.sha256(data).hexdigest())
            self.assertFalse(r['actual_device_verified'])
            self.assertFalse(r['flash_allowed'])

    def test_bad_fault_location(self):
        for fault,at in (('unknown',1),('lost_after_apply',0),('lost_after_apply',2),(None,1),('wrong_readback',1)):
            with self.assertRaises(ValueError): replay(b'x',fault=fault,fault_at=at)

    def test_original_packages_if_available(self):
        root=Path(os.environ.get('FOTA_FIXTURES','fixtures'))
        for side in ('left','right'):
            path=next(root.rglob('*153_'+side+'_FotaPackage.bin'),None)
            if path is None: self.skipTest('Private firmware fixtures unavailable')
            data=path.read_bytes()
            for partner in (False,True):
                r=replay(data,partner=partner)
                self.assertEqual(r['confirmed_pages'],5412)
                self.assertTrue(r['simulated_readback_verified'])
                self.assertEqual(r['reconstructed_package_sha256'],hashlib.sha256(data).hexdigest())
