import struct
import unittest

from airreps.airreps_fota import QUERIES, TWS_SEQUENCE
from airreps.race_capture import analyze
from airreps.btsnoop_import import records
from tests.test_hardware_trace import RESPONSES

HEADER=b'btsnoop\0'+struct.pack('>II',1,1002)


def packet(payload,flags=0,drops=0):
    return struct.pack('>IIIIQ',len(payload),len(payload),flags,drops,0)+payload


def acl(payload,handle=7,pb=2,rx=False):
    return packet(b'\x02'+struct.pack('<HH',handle|(pb<<12),len(payload))+payload,int(rx))


def att(raw,rx=False,attr=None):
    data=bytes((0x1b if rx else 0x12,))+struct.pack('<H',attr if attr is not None else 12 if rx else 11)+raw
    return struct.pack('<HH',len(data),4)+data


def rec(raw,d='tx'):
    return dict(direction=d,hex=raw.hex())


class CorrelationTests(unittest.TestCase):
    def test_known_capture(self):
        entries=[]
        for name in TWS_SEQUENCE:
            entries.append(rec(QUERIES[name]))
            entries.extend(rec(bytes.fromhex(x),'rx') for x in RESPONSES[name])
        r=analyze(entries)['diagnostic_correlation']
        self.assertEqual(r['matching_profiles'],9)
        self.assertTrue(r['all_requests_match_profiles'])
        self.assertFalse(r['request_reply_pairing_verified'])

    def test_missing_ack_and_duplicate(self):
        tx=rec(QUERIES['state_partner'])
        rx=rec(bytes.fromhex(RESPONSES['state_partner'][-1]),'rx')
        ack=rec(bytes.fromhex(RESPONSES['state_partner'][0]),'rx')
        for entries in ([tx,rx],[tx,ack,ack,rx],[tx,ack,rx,rx],[tx,tx,ack,rx],[tx]):
            r=analyze(entries)['diagnostic_correlation']
            self.assertFalse(r['all_requests_match_profiles'])
            self.assertTrue(r['ambiguity_detected'])

    def test_battery_requires_both_layers(self):
        tx=rec(bytes.fromhex('055a0b00010d0507055a0300d60c00'))
        ack=rec(bytes.fromhex('055b0300010d00'),'rx')
        inner=rec(bytes.fromhex('055d0b00010d0507055b0300d60c00'),'rx')
        reply=rec(bytes.fromhex('055d0d00010d0507055d0500d60c000064'),'rx')
        self.assertTrue(analyze([tx,ack,inner,reply])['diagnostic_correlation']['all_requests_match_profiles'])
        self.assertFalse(analyze([tx,ack,reply])['diagnostic_correlation']['all_requests_match_profiles'])

    def test_relay_rejection_not_success(self):
        r=analyze([rec(QUERIES['state_partner']),rec(bytes.fromhex('055b0300010dff'),'rx')])['diagnostic_correlation']
        self.assertEqual(r['requests'][0]['outcome'],'relay_rejected')
        self.assertFalse(r['all_requests_match_profiles'])


class BtsnoopTests(unittest.TestCase):
    def test_fragmented_acl_and_unrelated_traffic(self):
        tx=QUERIES['state']
        rx=bytes.fromhex(RESPONSES['state'][-1])
        data=att(tx)
        raw=HEADER+acl(data[:6])+acl(att(b'other'),handle=8)+acl(data[6:],pb=1)+acl(att(rx,True),rx=True)
        selected=list(records(raw,7,11,12))
        self.assertEqual(selected,[rec(tx),rec(rx,'rx')])
        self.assertTrue(analyze(selected)['diagnostic_correlation']['all_requests_match_profiles'])

    def test_terminal_disconnect_and_reuse(self):
        p=acl(att(QUERIES['state']))
        disconnect=packet(bytes.fromhex('04050400070013'),3)
        self.assertEqual(len(list(records(HEADER+p+disconnect,7,11,12))),1)
        with self.assertRaisesRegex(ValueError,'reused'):
            list(records(HEADER+p+disconnect+p,7,11,12))

    def test_truncated_or_lost_capture(self):
        p=acl(att(QUERIES['state']))
        for raw in (HEADER+p[:-1],HEADER+packet(b'\x01',drops=1),HEADER+acl(att(QUERIES['state'])[:6])):
            with self.assertRaises(ValueError):
                list(records(raw,7,11,12))

    def test_invalid_direction_and_orphan(self):
        for p in (acl(att(QUERIES['state'],attr=12)),acl(b'abc',pb=1)):
            with self.assertRaises(ValueError):
                list(records(HEADER+p,7,11,12))

    def test_explicit_distinct_handles(self):
        with self.assertRaises(ValueError):
            list(records(HEADER,7,11,11))
