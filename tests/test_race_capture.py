import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from airreps.airreps_fota import QUERIES, TWS_SEQUENCE
from airreps.control_codec import PROFILE, request
from airreps.race_catalog import catalog, describe
from airreps.race_capture import analyze, classify, load
from tests.test_hardware_trace import RESPONSES


def record(direction,raw):
    return dict(direction=direction,hex=raw.hex())


def frame(kind,cid,payload=b''):
    return bytes((5,kind))+struct.pack('<HH',len(payload)+2,cid)+payload


class RaceCaptureTests(unittest.TestCase):
    def test_catalog_covers_policy_and_legacy_profiles(self):
        ids={int(e['command_id'],16) for e in catalog()['entries']}
        self.assertEqual(len(ids),20)
        self.assertTrue(all(cid in ids for cid,_,_ in PROFILE.values()))
        for name,raw in QUERIES.items():
            r=classify(raw,'tx')
            self.assertEqual(r['family'],'diagnostic')
            self.assertTrue(r['outbound_profile_allowed'])
        self.assertFalse(catalog()['live_permission_from_catalog'])

    def test_replayed_hardware_fixture(self):
        records=[]
        for name in TWS_SEQUENCE:
            records.append(record('tx',QUERIES[name]))
            for raw in RESPONSES[name]:
                records.append(record('rx',bytes.fromhex(raw)))
        r=analyze(records)
        self.assertTrue(r['all_frames_complete'])
        self.assertEqual(r['unknown_frames'],0)
        self.assertEqual(r['rejected_outbound_profiles'],0)
        self.assertEqual(len(r['state_observations']),2)
        for observation in r['state_observations']:
            self.assertEqual(observation['observation']['raw_state_hex'],'ffff')
            self.assertFalse(observation['observation']['semantics_verified'])
        self.assertFalse(r['request_reply_pairing_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_fragmentation_and_coalescing(self):
        tx=QUERIES['state']
        rx=bytes.fromhex(RESPONSES['state'][-1])
        r=analyze([record('tx',tx[:3]),record('rx',rx[:2]),
                   record('tx',tx[3:]+tx),record('rx',rx[2:]+rx)])
        self.assertEqual(r['frames'],4)
        self.assertTrue(r['all_frames_complete'])
        self.assertEqual(len(r['state_observations']),2)

    def test_incomplete_tail_reported_not_resynchronized(self):
        r=analyze([record('tx',QUERIES['state'][:-1])])
        self.assertEqual(r['frames'],0)
        self.assertFalse(r['all_frames_complete'])
        self.assertEqual(r['trailing_fragment_bytes']['tx'],len(QUERIES['state'])-1)
        with self.assertRaises(ValueError):
            analyze([record('tx',b'\x00'+QUERIES['state'])])

    def test_legacy_updates_and_unknown_classified_but_not_allowed(self):
        records=[record('tx',request(stage,partner=partner))
                 for stage in PROFILE for partner in (False,True)]
        records.append(record('tx',frame(0x5a,0xffff)))
        r=analyze(records)
        self.assertEqual(r['rejected_outbound_profiles'],15)
        self.assertEqual(r['unknown_frames'],1)
        self.assertFalse(r['live_transaction_verified'])

    def test_known_family_invalid_payload(self):
        r=classify(frame(0x5a,0x1c04,b'\x00'),'tx')
        self.assertEqual(r['name'],'state')
        self.assertFalse(r['outbound_profile_allowed'])
        r=classify(frame(0x5d,0x1c04,b'\x00\x01'),'rx')
        self.assertTrue(r['state_decode_error'])
        self.assertNotIn('state_observation',r)

    def test_relay_ack_is_not_inner_reply(self):
        r=classify(bytes.fromhex('055b0300010dff'),'rx')
        self.assertEqual(r['name'],'relay_ack')
        self.assertEqual(r['status_byte'],255)
        self.assertIsNone(r['outbound_profile_allowed'])
        inner=QUERIES['state_partner']
        with self.assertRaises(ValueError):
            classify(frame(0x5a,0x0d01,b'\x05\x07'+inner),'tx')

    def test_invalid_records_and_direction(self):
        for rec in ({},dict(direction='rx',hex='0'),
                    dict(direction='rx',hex='05 5b'),
                    record('rx',QUERIES['state'])):
            with self.assertRaises(ValueError):
                analyze([rec])

    def test_load_reports_digest_without_payload(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'capture.jsonl'
            p.write_text(json.dumps(record('tx',QUERIES['identity']))+'\n')
            r=load(p)
            self.assertEqual(len(r['capture_sha256']),64)
            self.assertNotIn(QUERIES['identity'].hex(),json.dumps(r))
