import unittest
from unittest.mock import patch
import struct

from airreps.classic_probe import collect,query,SocketTransport
from airreps.airreps_fota import QUERIES,TWS_SEQUENCE,decode_query
from airreps.transport_compare import compare
from tests.test_hardware_trace import RESPONSES
from airreps.control_codec import request


class FakeStream:
    def __init__(self,replies=None):
        self.replies=replies if replies is not None else {
            QUERIES[n]:[bytes.fromhex(x) for x in RESPONSES[n]] for n in TWS_SEQUENCE}
        self.writes=[]
        self.chunks=[]
    def send(self,raw,timeout):
        self.writes.append(raw)
        self.chunks.extend(self.replies.get(raw,[]))
    def receive(self,timeout):
        if not self.chunks:
            raise TimeoutError('fixture')
        return self.chunks.pop(0)


class ClassicProbeTests(unittest.TestCase):
    def test_full_diagnostic_replay(self):
        stream=FakeStream()
        r=collect(stream,1,{})
        self.assertTrue(r['information_complete'])
        self.assertEqual(stream.writes,[QUERIES[n] for n in TWS_SEQUENCE])
        self.assertFalse(r['physical_reference_binding_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_fragmented_ack_and_reply(self):
        b=bytes.fromhex(''.join(RESPONSES['state_partner']))
        stream=FakeStream({QUERIES['state_partner']:[b[:3],b[3:8],b[8:]]})
        self.assertEqual(query(stream,'state_partner',1)['state_hex'],'ffff')

    def test_wrong_missing_duplicate_or_extra_response(self):
        ack,reply=map(bytes.fromhex,RESPONSES['state_partner'])
        for chunks in ([reply],[ack,ack,reply],[ack+reply+reply],
                       [ack+reply+b'\x05'],[bytes.fromhex('055b0300010dff')]):
            with self.subTest(chunks=chunks),self.assertRaises(ValueError):
                query(FakeStream({QUERIES['state_partner']:chunks}),'state_partner',1)

    def test_first_error_stops_no_retry(self):
        stream=FakeStream()
        stream.replies[QUERIES['identity']]=[]
        report={}
        with self.assertRaises(TimeoutError):
            collect(stream,1,report)
        self.assertEqual(stream.writes,[QUERIES['build'],QUERIES['identity']])
        self.assertEqual(report['phase'],'identity')
        self.assertFalse(report['information_complete'])

    def test_reject_unsupported_name(self):
        stream=FakeStream()
        with self.assertRaises(ValueError):
            query(stream,'commit',1)
        self.assertEqual(stream.writes,[])

    def test_socket_policy_rejects_mutation_and_memory_reads(self):
        from unittest.mock import Mock
        t=SocketTransport.__new__(SocketTransport)
        t.sock=Mock()
        for raw in (request('commit'),bytes.fromhex('055a08000304000100480100')):
            with self.assertRaises(ValueError):
                t.send(raw,1)
        t.sock.sendall.assert_not_called()
        t.send(QUERIES['build'],1)
        t.sock.sendall.assert_called_once_with(QUERIES['build'])

    def test_transport_comparison(self):
        r=collect(FakeStream(),1,{})
        ble={'queries':r['queries'],'flash_allowed':False}
        result=compare(ble,r)
        self.assertTrue(result['build_strings_match'])
        self.assertTrue(result['sides']['left']['layout_matches'])
        self.assertFalse(result['same_physical_pair_verified'])
        self.assertFalse(result['transport_equivalence_verified'])
        self.assertFalse(result['flash_allowed'])

    def test_comparison_rejects_incomplete_or_modified(self):
        import copy
        r=collect(FakeStream(),1,{})
        ble={'queries':copy.deepcopy(r['queries']),'flash_allowed':False}
        ble['queries']['state']['state_hex']='0000'
        with self.assertRaisesRegex(ValueError,'Decoded response mismatch'):
            compare(ble,r)
        r['information_complete']=False
        with self.assertRaises(ValueError):
            compare(ble,r)
