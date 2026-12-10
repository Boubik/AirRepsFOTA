import unittest
from airreps.sector_backup import ADDRESSES, PAGE, request, read_pass, ACK
from tests.test_sector_backup import fake, frame


class MultiReplyTests(unittest.IsolatedAsyncioTestCase):
    async def test_split_replies(self):
        for partner in (False, True):
            for count in (2, 4, 8, 16):
                c = fake()
                expected = bytearray()
                for j in range(0, len(ADDRESSES), count):
                    addresses = ADDRESSES[j:j+count]
                    frames = b''
                    for a in addresses:
                        data = bytes([a//PAGE % 256])*PAGE
                        expected.extend(data)
                        frames += frame(a, partner, data)
                    c.replies[request(addresses[0],partner,pages=count)] = (ACK if partner else b'') + frames
                self.assertEqual(await read_pass(c,.5,partner,chunk_pages=count),bytes(expected))
                self.assertEqual(len(c.writes),16//count)

    async def test_duplicate_or_out_of_order(self):
        a,b = ADDRESSES[:2]
        for first,second in ((a,a),(b,a)):
            c=fake(); c.replies[request(a,False,pages=2)]=frame(first,False)+frame(second,False)
            with self.assertRaisesRegex(ValueError,'Address/storage'):
                await read_pass(c,.5,False,chunk_pages=2)
            self.assertEqual(len(c.writes),1)

    async def test_incomplete_chunk_stops(self):
        c=fake(); a=ADDRESSES[0]
        c.replies[request(a,False,pages=2)]=frame(a,False)
        with self.assertRaises(TimeoutError): await read_pass(c,.01,False,chunk_pages=2)
        self.assertEqual(len(c.writes),1)

    async def test_wrong_length(self):
        c=fake(); a=ADDRESSES[0]
        c.replies[request(a,False,pages=2)]=frame(a,False,b'x'*128)
        with self.assertRaisesRegex(ValueError,'data=128'):
            await read_pass(c,.5,False,chunk_pages=2)

    async def test_duplicate_relay_ack_stops(self):
        c=fake(); a,b=ADDRESSES[:2]
        c.replies[request(a,True,pages=2)]=ACK+frame(a,True)+ACK+frame(b,True)
        with self.assertRaisesRegex(ValueError,'duplicate relay ACK'):
            await read_pass(c,.5,True,chunk_pages=2)
        self.assertEqual(len(c.writes),1)
