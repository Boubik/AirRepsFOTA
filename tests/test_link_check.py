import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from airreps.link_check import observe, timing_summary

INITIAL=(('right','left'),('31.6.505.23',)*2)


class LinkCheckTests(unittest.IsolatedAsyncioTestCase):
    async def test_complete_two_cycles(self):
        r={}
        client=SimpleNamespace(is_connected=True)
        with patch('airreps.link_check.bind',new=AsyncMock(return_value=INITIAL)) as binding, \
             patch('airreps.link_check.read_destinations',new=AsyncMock(return_value={'matches_partner_found_trace':True})), \
             patch('airreps.link_check.read_battery',new=AsyncMock(side_effect=[100,92,99,91])) as battery:
            result=await observe(client,1,{},r,cycles=2)
        self.assertIs(result,r)
        self.assertTrue(r['observation_complete'])
        self.assertEqual(r['completed_cycles'],2)
        self.assertEqual(binding.await_count,5)
        self.assertEqual(battery.await_count,4)
        self.assertEqual(r['cycles'][1]['partner_role_0_percent'],91)
        self.assertEqual(r['operation_timing']['battery_agent']['count'],2)
        self.assertFalse(r['flash_allowed'])
        self.assertFalse(r['future_link_stability_verified'])

    async def test_interruption_retains_only_completed_cycles(self):
        r={}
        with patch('airreps.link_check.bind',new=AsyncMock(return_value=INITIAL)), \
             patch('airreps.link_check.read_destinations',new=AsyncMock(return_value={'matches_partner_found_trace':True})), \
             patch('airreps.link_check.read_battery',new=AsyncMock(side_effect=[100,90,TimeoutError()])) as battery:
            with self.assertRaises(TimeoutError):
                await observe(SimpleNamespace(is_connected=True),1,{},r,cycles=3)
        self.assertEqual(battery.await_count,3)
        self.assertEqual(r['completed_cycles'],1)
        self.assertEqual(r['phase'],'battery_agent')
        self.assertFalse(r['observation_complete'])

    async def test_role_change_stops_before_partner(self):
        changed=(('left','right'),INITIAL[1])
        r={}
        with patch('airreps.link_check.bind',new=AsyncMock(side_effect=[INITIAL,changed])), \
             patch('airreps.link_check.read_destinations',new=AsyncMock(return_value={'matches_partner_found_trace':True})), \
             patch('airreps.link_check.read_battery',new=AsyncMock(return_value=100)) as battery:
            with self.assertRaisesRegex(ValueError,'Role or version changed'):
                await observe(SimpleNamespace(is_connected=True),1,{},r)
        self.assertEqual(battery.await_count,1)
        self.assertEqual(r['completed_cycles'],0)

    async def test_disconnected_and_invalid_cycle_count(self):
        for n in (0,11,True):
            with self.assertRaises(ValueError):
                await observe(SimpleNamespace(is_connected=True),1,{}, {},cycles=n)
        with patch('airreps.link_check.bind',new=AsyncMock()) as binding:
            with self.assertRaisesRegex(ValueError,'Disconnected'):
                await observe(SimpleNamespace(is_connected=False),1,{}, {})
            binding.assert_not_awaited()

    def test_timings(self):
        self.assertIsNone(timing_summary([]))
        self.assertEqual(timing_summary([.01,.03,.02]),
                         dict(count=3,minimum_ms=10,median_ms=20,maximum_ms=30))
