import unittest
from airreps.airreps_fota import (decode_tws, matches_query, session, QUERIES, TWS_SEQUENCE, relay_query, TWS_DIRECT)
from tests.test_v03 import FakeClient

def hx(s): return bytes.fromhex(s)
IDENTITY_R=hx('055D3700091C0001FF311F06F901A50019040E533530355F636320756C7472610000000000000041423135363241455F454E432B5F520000000000')
IDENTITY_L=IDENTITY_R.replace(b'ENC+_R',b'ENC+_L')
PART=hx('055D1A00001C0002FF00000040240000B01B00FF010000601A0000C00900')
VERSION=hx('055D1200071C0001FF0C33312E362E3530352E313635')
STATE=hx('055D0700041C0001FFFFFF')
ACK=hx('055B0300010D00')
def wrap(data): return b'\x05\x5d'+(len(data)+4).to_bytes(2,'little')+b'\x01\x0d\x05\x07'+data
class TraceTests(unittest.TestCase):
    def test_direct(self):
        self.assertEqual(decode_tws('identity',IDENTITY_R)['side'],'right')
        self.assertEqual(decode_tws('version',VERSION)['version'],'31.6.505.165')
        self.assertEqual(decode_tws('state',STATE)['state_hex'],'ffff')
        self.assertEqual(len(decode_tws('tws_partition',PART)['records']),2)
    def test_relay(self):
        self.assertEqual(QUERIES['version_partner'].hex(),'055a0c00010d0507055a0400071c01ff')
        self.assertFalse(matches_query('version_partner',ACK))
        self.assertTrue(matches_query('version_partner',wrap(VERSION)))
        self.assertFalse(matches_query('version_partner',wrap(STATE)))
        self.assertEqual(decode_tws('identity_partner',wrap(IDENTITY_L))['side'],'left')
    def test_legacy_notification(self):
        from airreps.airreps_fota import decode_query
        data=hx('055d0400001c0000')
        self.assertTrue(matches_query('partition',data))
        self.assertEqual(decode_query('partition',data)['status'],'unknown response layout')
    def test_reject(self):
        for name,data in [('identity',IDENTITY_R[:-1]),('identity',IDENTITY_R.replace(b'S505',b'S506')),('tws_partition',hx('055d0400001c0000')),('version_partner',ACK),('state',STATE[:6]+b'\x01'+STATE[7:])]:
            with self.subTest(name=name),self.assertRaises(ValueError): decode_tws(name,data)
        with self.assertRaises(ValueError): relay_query(hx('055a0200021c'))
        with self.assertRaises(ValueError): matches_query('state_partner',hx('055b0300010d01'))
class TWSClient(FakeClient):
    def __init__(self,same_side=False):
        super().__init__()
        for k,data in [('identity',IDENTITY_R),('version',VERSION),('tws_partition',PART),('state',STATE)]:
            self.replies[QUERIES[k]]=data
            self.replies[QUERIES[k+'_partner']]=ACK+wrap(IDENTITY_L if k=='identity' and not same_side else data)
class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_whole_trace(self):
        c=TWSClient(); result=await session(c,TWS_SEQUENCE,.1)
        self.assertEqual(list(result),list(TWS_SEQUENCE)); self.assertEqual(result['identity_partner']['side'],'left')
        self.assertEqual(c.writes,[QUERIES[k] for k in TWS_SEQUENCE]); self.assertTrue(c.stopped)
    async def test_same_side_stops(self):
        c=TWSClient(True); result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('error',result['identity_partner']); self.assertEqual(len(c.writes),3)
    async def test_missing_relay_reply_stops(self):
        c=TWSClient(); c.replies[QUERIES['identity_partner']]=ACK
        result=await session(c,TWS_SEQUENCE,.01)
        self.assertIn('error',result['identity_partner']); self.assertEqual(len(c.writes),3)

    async def test_missing_ack_rejected(self):
        c=TWSClient()
        c.replies[QUERIES['identity_partner']]=wrap(IDENTITY_L)
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('Missing relay acknowledgement',result['identity_partner']['error'])
        self.assertEqual(len(c.writes),3)

    async def test_duplicate_ack_rejected(self):
        c=TWSClient()
        c.replies[QUERIES['identity_partner']]=ACK+ACK+wrap(IDENTITY_L)
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('Duplicate relay acknowledgement',result['identity_partner']['error'])
        self.assertEqual(len(c.writes),3)

    async def test_unexpected_response_rejected(self):
        c=TWSClient()
        c.replies[QUERIES['identity']]=VERSION+IDENTITY_R
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('Unexpected diagnostic response',result['identity']['error'])
        self.assertEqual(len(c.writes),2)

    async def test_duplicate_reply_rejected_before_next_send(self):
        c=TWSClient()
        c.replies[QUERIES['identity']]=IDENTITY_R+IDENTITY_R
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('Unexpected queued diagnostic response',result['identity']['error'])
        self.assertEqual(len(c.writes),2)

    async def test_partial_tail_rejected(self):
        c=TWSClient()
        c.replies[QUERIES['identity']]=IDENTITY_R+VERSION[:3]
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('Partial RACE frame',result['identity']['error'])
        self.assertEqual(len(c.writes),2)

    async def test_ambiguous_nack_never_allows_retry(self):
        c=TWSClient()
        c.replies[QUERIES['identity_partner']]=hx('055b0300010dff')+wrap(IDENTITY_L)
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('Unexpected queued diagnostic response',result['identity_partner']['error'])
        self.assertNotIn('relay_rejected_ff',result['identity_partner'])
        self.assertEqual(len(c.writes),3)

    async def test_notification_overflow_stops(self):
        c=TWSClient()
        c.replies[QUERIES['identity']]=hx('055d0500d60c000064')*70+IDENTITY_R
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertIn('overflowing diagnostic receive stream',result['identity']['error'])
        self.assertEqual(len(c.writes),2)

    async def test_exchange_uses_shared_deadline(self):
        import asyncio
        c=TWSClient()
        handle=None
        async def slow_write(tx,data,response):
            nonlocal handle
            await asyncio.sleep(.08)
            handle=asyncio.get_running_loop().call_later(.08,c.callback,None,c.replies[data])
        c.write_gatt_char=slow_write
        # Both portions individually fit, but the combined exchange does not.
        try:
            with self.assertRaisesRegex(RuntimeError,'TimeoutError'):
                await session(c,('build',),.12)
            self.assertTrue(c.stopped)
        finally:
            if handle is not None:
                handle.cancel()

    async def test_malformed_late_callback_wakes_receiver(self):
        import asyncio
        c=TWSClient()
        handle=None
        async def bad_write(tx,data,response):
            nonlocal handle
            handle=asyncio.get_running_loop().call_soon(c.callback,None,hx('00000000'))
        c.write_gatt_char=bad_write
        try:
            with self.assertRaisesRegex(RuntimeError,'Invalid or overflowing diagnostic receive stream'):
                await session(c,('build',),.2)
        finally:
            if handle is not None:
                handle.cancel()

    async def test_late_duplicate_during_cleanup_invalidates_success(self):
        c=TWSClient()
        async def stop(rx):
            c.callback(None,STATE)
        c.stop_notify=stop
        with self.assertRaisesRegex(ValueError,'ambiguous receive stream during notification cleanup'):
            await session(c,TWS_SEQUENCE,.1)

    async def test_late_frame_revokes_nack_retry(self):
        c=TWSClient()
        c.replies[QUERIES['identity_partner']]=hx('055b0300010dff')
        async def stop(rx):
            c.callback(None,wrap(IDENTITY_L))
        c.stop_notify=stop
        result=await session(c,TWS_SEQUENCE,.1)
        self.assertNotIn('relay_rejected_ff',result['identity_partner'])
        self.assertIn('ambiguous receive stream during notification cleanup',result['identity_partner']['error'])
