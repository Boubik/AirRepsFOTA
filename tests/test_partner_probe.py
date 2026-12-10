import struct
import unittest
from unittest.mock import AsyncMock, patch

from airreps.airreps_fota import QUERIES
from airreps.flash_probe import READ_REQUEST, ADDRESS
from airreps.partner_probe import ACK, PARTNER_REQUEST, decode_partner_page, verify_pair
from tests.test_flash_probe import page, reply, client


def envelope(inner):
    return b'\x05\x5d' + struct.pack('<H', len(inner)+4) + b'\x01\x0d\x05\x07' + inner


def partner_reply(data=None):
    return envelope(reply(page(b'L') if data is None else data))


def paired(response=None):
    c = client()
    c.replies[PARTNER_REQUEST] = ACK + partner_reply() if response is None else response
    return c


class PartnerTests(unittest.IsolatedAsyncioTestCase):
    def test_fixed_command(self):
        self.assertEqual(PARTNER_REQUEST.hex(), '055a1000010d0507055a08000304000100480100')

    def test_valid_inner_types(self):
        self.assertEqual(decode_partner_page(partner_reply()), page(b'L'))
        inner = reply(page(b'L'))
        self.assertEqual(decode_partner_page(envelope(b'\x05\x5d'+inner[2:])), page(b'L'))

    def test_bad_envelope(self):
        for bad in (partner_reply()[:-1], envelope(reply(address=ADDRESS+256)),
                    envelope(reply(status=1)), reply(),
                    envelope(reply()).replace(b'\x05\x07', b'\x05\x08', 1)):
            with self.assertRaises(ValueError): decode_partner_page(bad)

    async def test_both_sides(self):
        c = paired()
        r = await verify_pair(c, .5)
        self.assertTrue(r['partner_flash_read_verified'])
        self.assertFalse(r['flash_allowed'])
        self.assertFalse(r['full_backup_verified'])
        self.assertEqual(r['sides']['left']['role'], 'partner')
        self.assertEqual(r['sides']['right']['role'], 'agent')
        self.assertEqual(c.writes.count(READ_REQUEST), 2)
        self.assertEqual(c.writes.count(PARTNER_REQUEST), 2)
        self.assertEqual(set(c.writes), {READ_REQUEST, PARTNER_REQUEST, QUERIES['build'], QUERIES['identity'], QUERIES['identity_partner']})
        self.assertTrue(c.stopped)

    async def test_rejected_ack(self):
        c = paired(ACK[:-1]+b'\x01'+partner_reply())
        with self.assertRaisesRegex(ValueError,'ACK'): await verify_pair(c, .5)
        self.assertEqual(c.writes.count(PARTNER_REQUEST),1)

    async def test_missing_ack(self):
        c = paired(partner_reply())
        with self.assertRaisesRegex(ValueError,'without'): await verify_pair(c, .5)

    async def test_direct_response_rejected(self):
        c = paired(ACK+reply(page(b'L')))
        with self.assertRaisesRegex(ValueError,'direct'): await verify_pair(c, .5)

    async def test_wrong_side(self):
        c = paired(ACK+partner_reply(page(b'R')))
        with self.assertRaisesRegex(ValueError,'side marker'): await verify_pair(c, .5)
        self.assertEqual(c.writes.count(PARTNER_REQUEST),1)

    async def test_timeout(self):
        c = paired(ACK)
        with self.assertRaises(TimeoutError): await verify_pair(c, .01)
        self.assertEqual(c.writes.count(PARTNER_REQUEST),1)
        self.assertTrue(c.stopped)

    async def test_changed_page(self):
        c = paired()
        with patch('airreps.partner_probe.read_partner', new=AsyncMock(side_effect=[page(b'L'),page(b'L')[:-1]+b'\xff'])):
            with self.assertRaisesRegex(ValueError,'repeated reads differ'): await verify_pair(c, .5)
