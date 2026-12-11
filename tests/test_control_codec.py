import hashlib
import unittest

from airreps.control_codec import PROFILE, FAULTS, request, decode_request, synthetic_response, confirmation, replay_control
from airreps.integrated_replay import run, validate_control_faults

# Independent literal vectors transcribed from the DEX write calls.
VECTORS={
    'fota_start':'055a0400081c01ff',
    'start_transaction':'055a04000a1c01ff',
    'unlock':'055a0600300401ff0000',
    'check_integrity':'055a0500011c01ff00',
    'write_state':'055a0600061c01ff1103',
    'stop':'055a0600031c0701ff04',
    'commit':'055a0400021c01ff',
}
PACKAGES={'left':b'L'*4097,'right':b'R'*4097}
HASHES={s:hashlib.sha256(b).hexdigest() for s,b in PACKAGES.items()}


class ControlCodecTests(unittest.TestCase):
    def test_exact_requests(self):
        for stage,expected in VECTORS.items():
            raw=bytes.fromhex(expected)
            self.assertEqual(request(stage),raw)
            self.assertEqual(request(stage,partner=True),
                bytes.fromhex('055a')+(len(raw)+4).to_bytes(2,'little')+bytes.fromhex('010d0507')+raw)
            self.assertEqual(decode_request(raw,stage),raw[6:])

    def test_commit_response_type_exception(self):
        for stage in PROFILE:
            expected=0x5b if stage=='commit' else 0x5d
            for partner in (False,True):
                r=synthetic_response(stage,partner=partner)
                self.assertEqual(r[1],expected)
                if partner: self.assertEqual(r[9],expected)
                self.assertTrue(confirmation(r,stage,partner=partner))
        self.assertEqual(synthetic_response('commit',partner=True).hex(),'055b0b00010d0507055b0300021c00')

    def test_bad_request(self):
        for stage in PROFILE:
            for partner in (False,True):
                r=request(stage,partner=partner)
                with self.assertRaises(ValueError): decode_request(r[:-1],stage,partner=partner)
                with self.assertRaises(ValueError): decode_request(r,stage,partner=not partner)
        with self.assertRaises(ValueError): request('erase')

    def test_faults(self):
        for stage in PROFILE:
            for partner in (False,True):
                self.assertTrue(replay_control(stage,partner=partner)['synthetic_confirmation_verified'])
                for fault in FAULTS:
                    with self.assertRaises(ValueError): replay_control(stage,partner=partner,fault=fault)
                if stage=='commit':
                    with self.assertRaisesRegex(ValueError,'BATTERY_LOW'):
                        replay_control(stage,partner=partner,fault='battery_low')

    def test_integrated_control_evidence(self):
        for agent in PACKAGES:
            report=run(PACKAGES,HASHES,agent)
            self.assertTrue(report['simulation_complete'])
            self.assertEqual(len(report['control_replays']),14)
            self.assertTrue(all(r['synthetic_confirmation_verified'] for r in report['control_replays']))

    def test_control_fault_stops_each_stage(self):
        for agent in PACKAGES:
            for side in PACKAGES:
                for stage in PROFILE:
                    r=run(PACKAGES,HASHES,agent,control_fault=(side,stage,'lost'))
                    self.assertFalse(r['simulation_complete'])
                    self.assertEqual(r['failure_stage'],dict(side=side,stage=stage))
                    self.assertIsNotNone(r['control_plane_error'])
                    self.assertFalse(r['flash_allowed'])
                    expected=[next(s for s in PACKAGES if s!=agent)] if stage=='commit' and side==agent else []
                    self.assertEqual(r['simulated_commits'],expected)

    def test_commit_low_battery_not_retried(self):
        for agent in PACKAGES:
            r=run(PACKAGES,HASHES,agent,control_fault=(agent,'commit','battery_low'))
            self.assertIn('BATTERY_LOW',r['control_plane_error'])
            self.assertTrue(r['requires_reconciliation'])
            self.assertEqual(r['automatic_retries'],0)
            self.assertFalse(r['simulation_complete'])

    def test_complete_control_fault_matrix(self):
        result=validate_control_faults()
        self.assertEqual(result['cases_checked'],200)
        self.assertEqual(result['partial_commit_cases'],16)
        self.assertTrue(result['exact_confirmed_prefix_checked'])
        self.assertTrue(result['no_automatic_retry_or_resume'])
        self.assertFalse(result['flash_allowed'])
