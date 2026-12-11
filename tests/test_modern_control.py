import unittest
from airreps.modern_control import PROFILE_1562,PINS,encode,decode,crosscheck
from airreps.outbound_policy import validate


class ModernControlTests(unittest.TestCase):
    def test_request_roundtrip_and_policy(self):
        for stage,(_,payload,_) in PROFILE_1562.items():
            for partner in (False,True):
                raw=encode(stage,partner=partner)
                self.assertEqual(decode(raw,stage,partner=partner),payload)
                with self.assertRaises(ValueError):
                    validate(raw)
                for altered in (raw[:-1],raw+b'\x00',raw[:-1]+bytes((raw[-1]^1,))):
                    with self.assertRaises(ValueError):
                        decode(altered,stage,partner=partner)
                with self.assertRaises(ValueError):
                    decode(raw,stage,partner=not partner)

    def test_control_crosscheck(self):
        r=crosscheck()
        self.assertEqual(len(r['profiles']),14)
        self.assertEqual(r['matched_legacy_requests'],12)
        self.assertEqual(len(PINS),17)
        self.assertEqual(r['firmware_partition_query_record_count'],1)
        self.assertTrue(all(x['outbound_policy_rejects'] for x in r['profiles']))
        self.assertFalse(r['reset_response_profile_verified'])
        self.assertFalse(r['response_body_and_ack_order_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_reset_has_no_recipient_list_and_no_claimed_response(self):
        self.assertEqual(decode(encode('detach_reset'),'detach_reset'),b'')
        self.assertIsNone(PROFILE_1562['detach_reset'][2])
        self.assertNotIn('stop',PROFILE_1562)
        with self.assertRaises(ValueError):
            encode('stop')
        with self.assertRaises(ValueError):
            encode('commit',partner=1)

    def test_fixture_wired_to_transfer_and_activation(self):
        import hashlib
        from airreps.ex1562_lab import model
        from airreps.activation_model import phase_model
        from airreps.modern_control import fixture_evidence
        packages={'left':b'L'*4096,'right':b'R'*4096}
        hashes={s:hashlib.sha256(v).hexdigest() for s,v in packages.items()}
        for agent in packages:
            t=model(packages,hashes,agent)
            c=phase_model(t,phase='commit')
            reset=phase_model(t,phase='reset',prior_commit=c)
            self.assertTrue(reset['synthetic_phase_complete'])
            for rows,n in ((t['modeled_prefix'],10),(c['completed_placeholders'],4),
                           (reset['completed_placeholders'],4)):
                fixtures=[row for row in rows if 'offline_request_fixture' in row]
                self.assertEqual(len(fixtures),n)
                for row in fixtures:
                    actual=row['offline_request_fixture']
                    self.assertEqual(actual,fixture_evidence(row['stage'],partner=row['role']=='partner'))
                    self.assertFalse(actual['transmitted'])
                    self.assertFalse(actual['live_response_verified'])
