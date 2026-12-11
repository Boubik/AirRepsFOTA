import struct
import unittest
from airreps.capture_survey import survey,UUIDS
from airreps.airreps_fota import QUERIES
from tests.test_hardware_trace import RESPONSES
from tests.test_btsnoop_correlation import HEADER,acl,att,packet


def pdu(data,rx=False):
    return acl(struct.pack('<HH',len(data),4)+data,rx=rx)


class CaptureSurveyTests(unittest.TestCase):
    def test_discovery_uuid_and_values(self):
        req=pdu(bytes.fromhex('080100ffff0328'))
        declarations=b'\x09\x15'+struct.pack('<HBH',10,8,11)+UUIDS['tx']+struct.pack('<HBH',11,16,12)+UUIDS['rx']
        raw=HEADER+req+pdu(declarations,True)+acl(att(QUERIES['state']))+acl(att(bytes.fromhex(RESPONSES['state'][0]),True),rx=True)
        result=survey(raw)
        self.assertEqual(len(result['candidates']),1)
        row=result['candidates'][0]
        self.assertEqual((row['connection'],row['tx_handle'],row['rx_handle']),('0x7','0xb','0xc'))
        self.assertTrue(row['both_characteristic_uuid_declarations_observed'])
        self.assertFalse(result['automatic_selection'])

    def test_cached_discovery_and_handle_reuse(self):
        traffic=acl(att(QUERIES['state']))+acl(att(bytes.fromhex(RESPONSES['state'][0]),True),rx=True)
        disconnect=packet(bytes.fromhex('04050400070013'),3)
        result=survey(HEADER+traffic+disconnect+traffic)
        self.assertEqual(len(result['candidates']),2)
        self.assertTrue(all(not c['both_characteristic_uuid_declarations_observed'] and
                            not c['single_observed_att_epoch'] for c in result['candidates']))

    def test_unrelated_att_not_a_candidate(self):
        self.assertEqual(survey(HEADER+acl(att(b'abc'))+acl(att(b'def',True),rx=True))['candidates'],[])
