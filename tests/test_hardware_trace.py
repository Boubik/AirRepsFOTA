"""Regression replay of S505 31.6.505.23 BLE replies; opaque identity metadata redacted."""
import unittest
from airreps.airreps_fota import session, TWS_SEQUENCE, QUERIES
from tests.test_v03 import FakeClient

RESPONSES = {'build': ['055b7300081e0000000000000000000000000000000000414231353632455f53444b5f000000000000000000000000000000000000000000000000000000000000000000000000323032332f31302f33302031323a32313a32390000000000000000000000000000000000000000000000000000000000'], 'identity': ['055d3700091c0001ff00000000000000000000533530355f636320756c7472610000000000000041423135363241455f454e432b5f520000000000'], 'identity_partner': ['055b0300010d00', '055d3f00010d0507055d3700091c0001ff00000000000000000000533530355f636320756c7472610000000000000041423135363241455f454e432b5f4c0000000000'], 'version': ['055d1100071c0001ff0b33312e362e3530352e3233'], 'version_partner': ['055b0300010d00', '055d1900010d0507055d1100071c0001ff0b33312e362e3530352e3233'], 'tws_partition': ['055d1a00001c0002ff00000040240000b01b00ff010000601a0000c00900'], 'tws_partition_partner': ['055b0300010d00', '055d2200010d0507055d1a00001c0002ff00000040240000b01b00ff010000601a0000c00900'], 'state': ['055d0700041c0001ffffff'], 'state_partner': ['055b0300010d00', '055d0f00010d0507055d0700041c0001ffffff']}

class HardwareTraceTests(unittest.IsolatedAsyncioTestCase):
    async def test_s505_23_ble_replay(self):
        client = FakeClient({QUERIES[name]: bytes.fromhex(''.join(frames))
                             for name, frames in RESPONSES.items()})
        result = await session(client, TWS_SEQUENCE, 0.5)
        self.assertEqual(list(result), list(TWS_SEQUENCE))
        self.assertFalse(any('error' in x for x in result.values()))
        for suffix, side in (('', 'right'), ('_partner', 'left')):
            self.assertEqual(result['identity'+suffix]['side'], side)
            self.assertEqual(result['version'+suffix]['version'], '31.6.505.23')
            self.assertEqual(result['state'+suffix]['state_hex'], 'ffff')
            self.assertEqual([(x['candidate_start'], x['candidate_length'])
                              for x in result['tws_partition'+suffix]['records']],
                             [(0x244000, 0x1bb000), (0x1a6000, 0x9c000)])
        self.assertEqual(client.writes, [QUERIES[n] for n in TWS_SEQUENCE])
        self.assertTrue(client.stopped)
