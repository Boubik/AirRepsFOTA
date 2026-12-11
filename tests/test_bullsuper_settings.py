import struct
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from airreps.bullsuper_factory import verify_methods
from airreps.bullsuper_settings import (PINS,observations,hypothetical_callback,
                                        compare_partition_replies)
from tests.test_hardware_trace import RESPONSES


def record(selector,address,**extra):
    return dict(selector=selector,candidate_start=address,**extra)


class SettingsTests(unittest.TestCase):
    def test_sdk_defaults_are_not_device_policy(self):
        r=observations()
        self.assertEqual(r['sdk_constructor_defaults']['battery_threshold'],50)
        self.assertEqual(r['sdk_constructor_defaults']['partial_read_flash_length_kb'],512)
        self.assertFalse(r['sdk_constructor_defaults']['fota_mode_assigned_in_constructor'])
        self.assertEqual(r['sdk_mode_to_background'],dict(Active=False,Background=True,Adaptive=True))
        self.assertTrue(r['sdk_information_queue_contains_nv_mutation_stages'])
        for k in ('sdk_information_queue_safe_to_copy','physical_battery_threshold_verified',
                  'filesystem_requirement_verified','flash_allowed'):
            self.assertFalse(r[k])

    def test_callback_exact_count_and_recipient(self):
        for count in (0,1,3):
            self.assertIsNone(hypothetical_callback([record(255,1)]*count))
        for a in (0,1,255):
            for b in (0,1,255):
                for x,y in ((0,0),(0,1),(0xffffffff,0xffffffff)):
                    self.assertIs(hypothetical_callback([record(a,x),record(b,y)]),
                                  a==b==255 and x==y)

    def test_rule_ignores_length_and_partition_id(self):
        self.assertTrue(hypothetical_callback([
            record(255,0x244000,kind=0,candidate_length=4096),
            record(255,0x244000,kind=1,candidate_length=8192)]))

    def test_invalid_fields(self):
        for rows in (None,{},[record(True,1)],[record(255,-1)],
                     [record(256,1)],[record(255,2**32)],[{}]):
            with self.assertRaises(ValueError):
                hypothetical_callback(rows)

    def test_existing_s505_trace(self):
        a=RESPONSES['tws_partition'][-1]
        b=RESPONSES['tws_partition_partner'][-1]
        r=compare_partition_replies(a,b)
        self.assertFalse(r['direct_sdk_callback_model'])
        self.assertFalse(r['relay_counterfactual_same_rule'])
        self.assertEqual([x['candidate_start'] for x in r['direct_records']],[0x244000,0x1a6000])
        self.assertFalse(r['relay_callback_behavior_verified'])
        self.assertFalse(r['filesystem_requirement_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_raw_reply_validation(self):
        a=RESPONSES['tws_partition'][-1]
        b=RESPONSES['tws_partition_partner'][-1]
        for x,y in ((a[:-2],b),(a,a),(b,b),(' '+a,b),(a,'00')):
            with self.assertRaises(ValueError):
                compare_partition_replies(x,y)

    def test_pin_profile_exact(self):
        rows=[dict(signature=k,instruction_sha256=v) for k,v in PINS.items()]
        self.assertEqual(verify_methods(rows,pins=PINS),16)
        with self.assertRaises(ValueError):
            verify_methods(rows[:-1],pins=PINS)
        with self.assertRaises(ValueError):
            verify_methods(rows+[rows[0]],pins=PINS)
