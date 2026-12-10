import struct
import unittest
from unittest.mock import AsyncMock, patch

from airreps.airreps_fota import QUERIES
from airreps.flash_probe import ADDRESS, READ_REQUEST, decode_page, identity_page, verify
from tests.test_hardware_trace import RESPONSES
from tests.test_v03 import FakeClient


def page(side=b'R'):
    data = bytearray(256)
    data[9:22] = b'S505_cc ultra'
    data[0x1d:0x2c] = b'AB1562AE_ENC+_' + side
    return bytes(data)


def reply(data=None, address=ADDRESS, status=0, storage=0):
    payload = struct.pack('<BBBBI', status, storage, 0, 0, address) + (page() if data is None else data)
    return struct.pack('<BBHH', 5, 0x5b, len(payload)+2, 0x0403) + payload


def client(response=None):
    responses = {QUERIES[k]: bytes.fromhex(''.join(v)) for k, v in RESPONSES.items()}
    responses[READ_REQUEST] = reply() if response is None else response
    return FakeClient(responses)


class FlashProbeTests(unittest.IsolatedAsyncioTestCase):
    def test_request(self):
        self.assertEqual(READ_REQUEST.hex(), '055a08000304000100480100')

    def test_decode(self):
        self.assertEqual(decode_page(reply()), page())

    def test_bad_reply(self):
        for bad in (reply(address=ADDRESS+256), reply(status=1), reply(storage=1),
                    reply()[:-1], reply(b'\0'*255), b'\x05\x5d'+reply()[2:]):
            with self.subTest(bad=bad[:14]):
                with self.assertRaises(ValueError):
                    decode_page(bad)

    def test_wrong_identity(self):
        for bad in (page(b'L'), bytes(256)):
            with self.assertRaises(ValueError):
                identity_page(bad, 'right')

    async def test_full_read(self):
        c = client()
        result = await verify(c, .5)
        self.assertTrue(result['repeated_read_matches'])
        self.assertFalse(result['flash_allowed'])
        self.assertFalse(result['partner_flash_read_verified'])
        self.assertEqual(c.writes.count(READ_REQUEST), 2)
        self.assertEqual(set(c.writes), {READ_REQUEST, QUERIES['build'], QUERIES['identity'], QUERIES['identity_partner']})
        self.assertTrue(c.stopped)

    async def test_wrong_side_stops(self):
        c = client(reply(page(b'L')))
        with self.assertRaisesRegex(ValueError, 'side marker'):
            await verify(c, .5)
        self.assertEqual(c.writes.count(READ_REQUEST), 1)

    async def test_timeout_stops(self):
        c = client(b'')
        with self.assertRaises(TimeoutError):
            await verify(c, .01)
        self.assertEqual(c.writes.count(READ_REQUEST), 1)
        self.assertTrue(c.stopped)

    async def test_repeat_mismatch(self):
        c = client()
        changed = page()[:-1]+b'\xff'
        with patch('airreps.flash_probe.read_page', new=AsyncMock(side_effect=[page(), changed])):
            with self.assertRaisesRegex(ValueError, 'reads differ'):
                await verify(c, .5)
