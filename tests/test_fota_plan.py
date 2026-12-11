import struct
import unittest
from airreps.workspace_status import START,LENGTH,COUNT,BITMAP_SIZE,RELAY_ACK,request,decode,read_status
from airreps.fota_plan import queue,simulate
from tests.test_v03 import FakeClient

RECORDS=[dict(selector=255,kind=0,unknown=0,candidate_start=START,candidate_length=LENGTH),
         dict(selector=255,kind=1,unknown=0,candidate_start=0x1a6000,candidate_length=0x9c000)]

def response(bitmap=None):
    bitmap=bytes([255])*BITMAP_SIZE if bitmap is None else bitmap
    payload=struct.pack('<BBBBIIH',0,1,255,0,START,LENGTH,len(bitmap))+bitmap
    return b'\x05\x5d'+struct.pack('<H',len(payload)+2)+b'\x33\x04'+payload

def wrap(frame):
    return b'\x05\x5d'+struct.pack('<H',len(frame)+4)+b'\x01\x0d\x05\x07'+frame

class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    def test_request(self):
        self.assertEqual(request(RECORDS).hex(),'055a0900330401ff0000402400')
        self.assertEqual(request(RECORDS,True).hex(),'055a1100010d0507055a0900330401ff0000402400')
        with self.assertRaisesRegex(ValueError,'workspace layout'):
            request([dict(RECORDS[0],candidate_start=0x15000),RECORDS[1]])

    def test_bitmap(self):
        r=decode(response())
        self.assertEqual(r['bitmap_set_bits'],COUNT)
        self.assertEqual(r['bitmap_clear_bits'],0)
        self.assertFalse(r['live_bitmap_semantics_verified'])
        b=bytes([0x80])+bytes(BITMAP_SIZE-1)
        self.assertEqual(decode(response(b))['bitmap_set_bits'],1)
        with self.assertRaises(ValueError): decode(response(bytes(BITMAP_SIZE-1)))

    async def test_routes(self):
        for partner in (False,True):
            cmd=request(RECORDS,partner)
            c=FakeClient({cmd:(RELAY_ACK+wrap(response())) if partner else response()})
            r=await read_status(c,.5,RECORDS,partner=partner)
            self.assertEqual(r['bitmap_set_bits'],COUNT)
            self.assertEqual(c.writes,[cmd]); self.assertTrue(c.stopped)

    async def test_missing_relay_ack(self):
        cmd=request(RECORDS,True)
        c=FakeClient({cmd:wrap(response())})
        with self.assertRaisesRegex(ValueError,'relay envelope'): await read_status(c,.5,RECORDS,partner=True)

    async def test_reject_invalid_workspace_before_write(self):
        c=FakeClient({})
        with self.assertRaises(ValueError): await read_status(c,.5,[],partner=False)
        self.assertEqual(c.writes,[])


class PlanTests(unittest.TestCase):
    def test_order_and_both_roles(self):
        for agent in ('left','right'):
            steps=queue(agent)
            partner='left' if agent=='right' else 'right'
            self.assertEqual([(s['side'],s['stage']) for s in steps[-6:]],
                             [(s,n) for n in ('battery','stop','commit') for s in (partner,agent)])
            for side in ('left','right'):
                names=[s['stage'] for s in steps if s['side']==side]
                self.assertLess(names.index('start_transaction'),names.index('erase_status'))
                self.assertLess(names.index('check_integrity'),names.index('commit'))

    def test_simulation_and_all_failures(self):
        p={'left':b'a'*4097,'right':b'b'*5000}
        for agent in p:
            r=simulate(p,agent)
            self.assertTrue(r['simulation_complete']); self.assertFalse(r['flash_allowed'])
            self.assertEqual(r['simulated_commits'][-1],agent)
            for i in range(1,len(queue(agent))+1):
                fail=simulate(p,agent,fail_at=i)
                self.assertFalse(fail['simulation_complete'])
                self.assertFalse(fail['resume_verified'])
                self.assertFalse(fail['flash_allowed'])
                self.assertEqual(fail['ambiguous_commit'],i>=len(queue(agent))-1)

    def test_capacity_and_missing_side(self):
        with self.assertRaises(ValueError): simulate({'left':b'a'},'left')
        with self.assertRaises(ValueError): simulate({'left':b'a'*(LENGTH+1),'right':b'b'},'left')
        with self.assertRaises(ValueError): simulate({'left':b'a','right':b'b'},'left',fail_at=0)
