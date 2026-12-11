import hashlib
import unittest
from unittest.mock import AsyncMock, patch
from airreps.fota_info import (DEST_REQUEST, OBSERVED_PARTNER_FOUND, decode_destinations,
                               read_destinations, collect, new_report, summarize_queries)
from airreps.telemetry import REQUEST, ACK, PARTNER_REQUEST, RELAY_ACK
from airreps.airreps_fota import QUERIES, TWS_SEQUENCE, decode_query
from tests.test_sector_backup import fake, frame
from tests.test_v03 import FakeClient
from tests.test_hardware_trace import RESPONSES


class FotaInfoTests(unittest.IsolatedAsyncioTestCase):
    def test_trace_and_unknown(self):
        self.assertTrue(decode_destinations(OBSERVED_PARTNER_FOUND)['matches_partner_found_trace'])
        self.assertFalse(decode_destinations(bytes.fromhex('055b0300000d00'))['matches_partner_found_trace'])
        self.assertFalse(decode_destinations(OBSERVED_PARTNER_FOUND)['destination_mapping_verified'])
        for data in ('055b0300000dff', '055b0800000d00000507', '055d0800000d000005070305'):
            with self.assertRaises(ValueError): decode_destinations(bytes.fromhex(data))

    async def test_destination_read(self):
        c = FakeClient({DEST_REQUEST: OBSERVED_PARTNER_FOUND})
        self.assertTrue((await read_destinations(c,.5))['matches_partner_found_trace'])
        self.assertEqual(c.writes,[DEST_REQUEST]); self.assertTrue(c.stopped)

    async def test_destination_timeout(self):
        c = FakeClient({})
        with self.assertRaises(TimeoutError): await read_destinations(c,.01)
        self.assertEqual(c.writes,[DEST_REQUEST]); self.assertTrue(c.stopped)

    async def test_complete_replay(self):
        c = fake()
        refs = {side: hashlib.sha256(frame(0x14800,bool(i))[(22 if i else 14):]).hexdigest()
                for i,side in enumerate(('right','left'))}
        c.replies[DEST_REQUEST] = OBSERVED_PARTNER_FOUND
        c.replies[REQUEST] = ACK + bytes.fromhex('055d0500d60c00003f')
        c.replies[PARTNER_REQUEST] = RELAY_ACK + bytes.fromhex('055d0b00010d0507055b0300d60c00055d0d00010d0507055d0500d60c00004a')
        r = await collect(c,.5,refs,new_report())
        self.assertTrue(r['information_complete']); self.assertTrue(r['reference_binding_verified'])
        self.assertEqual(r['battery']['role_0_percent_samples'],[63,63])
        self.assertEqual(r['battery']['partner_role_0_percent_samples'],[74,74])
        self.assertEqual(r['battery']['agent_side'],'right')
        self.assertEqual(r['battery']['partner_side'],'left')
        self.assertTrue(r['battery']['route_binding_verified'])
        self.assertFalse(r['battery']['physical_mapping_verified'])
        self.assertEqual(c.writes.count(PARTNER_REQUEST),2)
        self.assertEqual(r['sides']['left']['state_interpretation'],'UNKNOWN (same-model trace)')
        self.assertFalse(r['flash_allowed']); self.assertFalse(r['power_readiness_verified'])
        self.assertNotIn('metadata_hex',str(r))
        self.assertEqual(c.writes.count(DEST_REQUEST),1)
        self.assertEqual(c.writes.count(REQUEST),2)

    async def test_failed_binding_stops_new_queries(self):
        c = fake(); r = new_report()
        with self.assertRaisesRegex(ValueError,'Live identity'):
            await collect(c,.5,{'left':'wrong','right':'wrong'},r)
        self.assertNotIn(DEST_REQUEST,c.writes); self.assertNotIn(REQUEST,c.writes)
        self.assertFalse(r['reference_binding_verified'])

    def test_role_change_fatal(self):
        queries = {n:decode_query(n,bytes.fromhex(RESPONSES[n][-1])) for n in TWS_SEQUENCE}
        with self.assertRaisesRegex(ValueError,'Identity or version changed'):
            summarize_queries(queries,(('left','right'),('31.6.505.23',)*2))

    async def test_failed_final_binding_no_approval(self):
        initial=(('right','left'),('31.6.505.23',)*2)
        queries = {n:decode_query(n,bytes.fromhex(RESPONSES[n][-1])) for n in TWS_SEQUENCE}
        r=new_report()
        with patch('airreps.fota_info.bind',new=AsyncMock(side_effect=[initial,ValueError('changed')])), \
             patch('airreps.fota_info.session',new=AsyncMock(return_value=queries)), \
             patch('airreps.fota_info.read_destinations',new=AsyncMock(return_value=decode_destinations(OBSERVED_PARTNER_FOUND))), \
             patch('airreps.fota_info.read_battery',new=AsyncMock(return_value=63)):
            with self.assertRaisesRegex(ValueError,'changed'): await collect(None,1,{},r)
        self.assertFalse(r['information_complete']); self.assertFalse(r['flash_allowed'])
