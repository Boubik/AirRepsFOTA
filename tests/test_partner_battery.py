import unittest
from airreps.telemetry import read_battery, PARTNER_REQUEST, RELAY_ACK, ACK
from tests.test_v03 import FakeClient

INNER_ACK = bytes.fromhex('055d0b00010d0507055b0300d60c00')
LEVEL = bytes.fromhex('055d0d00010d0507055d0500d60c00004a')
DIRECT = bytes.fromhex('055d0500d60c00003f')


class PartnerBatteryTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_trace(self):
        c = FakeClient({PARTNER_REQUEST: RELAY_ACK + INNER_ACK + LEVEL})
        self.assertEqual(await read_battery(c,.5,partner=True),74)
        self.assertEqual(c.writes,[PARTNER_REQUEST])
        self.assertTrue(c.stopped)

    async def test_direct_notifications_never_count_as_partner(self):
        c = FakeClient({PARTNER_REQUEST: ACK + DIRECT + RELAY_ACK + INNER_ACK + DIRECT + LEVEL})
        self.assertEqual(await read_battery(c,.5,partner=True),74)
        c = FakeClient({PARTNER_REQUEST: RELAY_ACK + INNER_ACK + DIRECT})
        with self.assertRaises(TimeoutError):
            await read_battery(c,.01,partner=True)

    async def test_missing_ack(self):
        for reply in (INNER_ACK+LEVEL, RELAY_ACK+LEVEL):
            c = FakeClient({PARTNER_REQUEST: reply})
            with self.assertRaisesRegex(ValueError,'ACK'):
                await read_battery(c,.5,partner=True)

    async def test_rejected_and_duplicate_ack(self):
        for reply in (bytes.fromhex('055b0300010dff'), RELAY_ACK*2+INNER_ACK+LEVEL, RELAY_ACK+INNER_ACK*2+LEVEL):
            c = FakeClient({PARTNER_REQUEST: reply})
            with self.assertRaisesRegex(ValueError,'ACK'):
                await read_battery(c,.5,partner=True)

    async def test_invalid_percent(self):
        c = FakeClient({PARTNER_REQUEST: RELAY_ACK+INNER_ACK+LEVEL[:-1]+b'\x65'})
        with self.assertRaisesRegex(ValueError,'battery status/role/level'):
            await read_battery(c,.5,partner=True)
