import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest

from airreps.airreps_fota import QUERIES
from airreps.sector_backup import ADDRESSES, START, SIZE, ACK, capture, decode, request, save
from tests.test_flash_probe import page
from tests.test_hardware_trace import RESPONSES
from tests.test_v03 import FakeClient


def frame(address, partner, data=None):
    if data is None:
        data = page(b'L' if partner else b'R') if address == 0x14800 else bytes([address//256 % 256])*256
    payload = struct.pack('<BBBBI', 0, 0, 0, 0, address) + data
    inner = struct.pack('<BBHH', 5, 0x5b, len(payload)+2, 0x0403) + payload
    return b'\x05\x5d'+struct.pack('<H',len(inner)+4)+b'\x01\x0d\x05\x07'+inner if partner else inner


def fake():
    replies = {QUERIES[k]: bytes.fromhex(''.join(v)) for k,v in RESPONSES.items()}
    for partner in (False, True):
        for addr in ADDRESSES:
            replies[request(addr,partner)] = (ACK if partner else b'')+frame(addr,partner)
    return FakeClient(replies)


class SectorTests(unittest.IsolatedAsyncioTestCase):
    def test_bounds(self):
        for address in (START-256, START+SIZE, START+1):
            with self.assertRaises(ValueError): request(address,False)
        self.assertEqual(request(0x14800, True).hex(), '055a1000010d0507055a08000304000100480100')

    def test_bad_address(self):
        for partner in (False,True):
            with self.assertRaisesRegex(ValueError,'Address/storage'): decode(frame(START+256,partner),START,partner)

    async def test_capture_save(self):
        c=fake(); images,r=await capture(c,.5)
        self.assertEqual(sum(c.writes.count(request(a,p)) for a in ADDRESSES for p in (False,True)),64)
        self.assertFalse(r['flash_allowed']); self.assertFalse(r['full_backup_verified'])
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/'backup'; save(out,images,r)
            self.assertEqual(json.loads((out/'manifest.json').read_text()),r)
            for side,data in images.items():
                self.assertEqual((out/f'{side}-0x14000.bin').read_bytes(),data)
                self.assertEqual(r['sides'][side]['sha256'],hashlib.sha256(data).hexdigest())
            with self.assertRaises(FileExistsError): save(out,images,r)

    async def test_timeout(self):
        c=fake(); c.replies.pop(request(START+256,False))
        with self.assertRaises(TimeoutError): await capture(c,.01)
        self.assertNotIn(request(START+512,False),c.writes)

    async def test_missing_ack(self):
        c=fake(); c.replies[request(START,True)]=frame(START,True)
        with self.assertRaisesRegex(ValueError,'Missing relay ACK'): await capture(c,.5)

    async def test_changed_data(self):
        c=fake(); original=c.write_gatt_char
        async def write(tx,data,response):
            if data==request(START,False) and data in c.writes:
                c.replies[data]=frame(START,False,b'\xff'*256)
            await original(tx,data,response)
        c.write_gatt_char=write
        with self.assertRaisesRegex(ValueError,'reads differ'): await capture(c,.5)

    async def test_wrong_side(self):
        c=fake(); c.replies[request(0x14800,True)]=ACK+frame(0x14800,True,page(b'R'))
        with self.assertRaisesRegex(ValueError,'side marker'): await capture(c,.5)
