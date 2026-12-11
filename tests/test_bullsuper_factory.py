import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from airreps.bullsuper_factory import (describe,activation_observation,verify_methods,
                                      source_check,PINS,CONTROLLERS)


class BullSuperFactoryTests(unittest.TestCase):
    def test_1562_and_1562e_select_ex_for_both_transports(self):
        for chip in ('AB1562','AB1562E'):
            for protocol,param in (('PROTOCOL_BLE','GattLinkParam'),('PROTOCOL_SPP','SppLinkParam')):
                r=describe(chip,protocol,connector_available=True,chip_initialized=True)
                self.assertEqual(r['controller'],'AB1562FotaControl')
                self.assertEqual(r['manager'],'AirohaFotaMgrEx1562')
                self.assertEqual(r['link_parameter'],param)
                self.assertFalse(r['actual_device_manager_verified'])
                self.assertFalse(r['flash_allowed'])

    def test_factory_prerequisites_and_unknown_labels(self):
        for connector,initialized in ((False,True),(True,False),(False,False)):
            r=describe('AB1562','PROTOCOL_BLE',connector_available=connector,chip_initialized=initialized)
            self.assertIsNone(r['controller'])
        r=describe('AB1562AE','PROTOCOL_BLE',connector_available=True,chip_initialized=True)
        self.assertIsNone(r['controller'])
        r=describe('AB1562E','unknown',connector_available=True,chip_initialized=True)
        self.assertIsNone(r['link_parameter'])

    def test_other_chip_families_not_ex(self):
        for chip,controller in (('AB155x','AB155xFotaControl'),
                                ('AB1568','AB1568FotaControl'),
                                ('AB1565_DUAL','AB1568RelayFotaControl'),
                                ('AB1568_DUAL','AB1568RelayFotaControl')):
            r=describe(chip,'PROTOCOL_SPP',connector_available=True,chip_initialized=True)
            self.assertEqual(r['controller'],controller)
            self.assertIsNone(r['manager'])
            self.assertFalse(r['distinct_transfer_and_apply_api_observed'])

    def test_pin_set_exact_and_complete(self):
        rows=[dict(signature=s,instruction_sha256=h) for s,h in PINS.items()]
        self.assertEqual(verify_methods(rows),14)
        for invalid in (rows[:-1],rows+[rows[0]], [dict(rows[0],instruction_sha256='0'*64)]+rows[1:]):
            with self.assertRaises(ValueError):
                verify_methods(invalid)

    def test_wrong_apk_rejected(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'other.apk'
            p.write_bytes(b'not the pinned APK')
            with self.assertRaisesRegex(ValueError,'APK digest'):
                source_check(p)

    def test_activation_is_observation_not_permission(self):
        r=activation_observation()
        self.assertFalse(r['partner_state_checked_in_this_dispatch'])
        self.assertTrue(r['nonmatching_state_falls_into_reset_branch'])
        self.assertTrue(r['reset_branch_is_not_verified_recovery'])
        self.assertFalse(r['flash_allowed'])
