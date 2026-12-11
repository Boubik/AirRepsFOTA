"""Outbound policy regression tests; mock transport only."""
import ast
from pathlib import Path
import struct
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from airreps.airreps_fota import QUERIES
from airreps.sector_backup import request
from airreps.control_codec import PROFILE
from airreps.outbound_policy import validate, send_readonly, TX_UUID


def frame(cid,payload=b''):
    return b'\x05\x5a'+struct.pack('<HH',len(payload)+2,cid)+payload


def relay(inner):
    return frame(0x0d01,b'\x05\x07'+inner)


class OutboundPolicyTests(IsolatedAsyncioTestCase):
    def test_existing_queries(self):
        for command in QUERIES.values():
            self.assertEqual(validate(command),'diagnostic')
        for command in ('055a0200000d','055a0300d60c00','055a0b00010d0507055a0300d60c00'):
            self.assertEqual(validate(bytes.fromhex(command)),'diagnostic')

    def test_existing_storage_modes(self):
        for partner in (False,True):
            for count in (1,2,4,8,16):
                self.assertEqual(validate(request(0x14000,partner,pages=count)),'storage_read')
            for count in (1,2,4,8,16,32,64,128):
                self.assertEqual(validate(request(0x15000,partner,pilot=True,large=True,pages=count)),'storage_read')
            for address in (0x15000,0x162000,0x19b000,0x1a5000,0x1a6000,0x241000):
                self.assertEqual(validate(request(address,partner,pilot=True,extended=True,fast=True,pages=16)),'storage_read')

    def test_workspace_fixed_bounds(self):
        for wrap in (lambda x:x,relay):
            self.assertEqual(validate(wrap(frame(0x0433,struct.pack('<BBBI',1,255,0,0x244000)))),'workspace_status')
            for address in (0x15000,0x244000):
                for n in (4096,16384,65536):
                    self.assertEqual(validate(wrap(frame(0x0431,struct.pack('<BBBII',1,255,0,address,n)))),'workspace_hash')
            for address in (*range(0x244000,0x244000+27*65536,65536),0x244000+0x1bb000-65536):
                self.assertEqual(validate(wrap(frame(0x0431,struct.pack('<BBBII',1,255,0,address,65536)))),'workspace_hash')
            for address,n in ((0x245000,65536),(0x244000+0x1bb000-65536+4096,65536),(0x245000,4096),(0x245000,16384),(0x244000,8192),(0x244000,1814528),(0x15000,32768)):
                with self.assertRaises(ValueError):
                    validate(wrap(frame(0x0431,struct.pack('<BBBII',1,255,0,address,n))))

    def test_offline_control_frames_never_allowed(self):
        for cid,payload,_ in PROFILE.values():
            raw=frame(cid,payload)
            for command in (raw,relay(raw)):
                with self.assertRaises(ValueError):
                    validate(command)
        for cid in (0x0402,0x0404,0xffff):
            for raw in (frame(cid),relay(frame(cid))):
                with self.assertRaises(ValueError):
                    validate(raw)

    def test_malformed_and_out_of_bounds(self):
        good=QUERIES['identity']
        malformed=(good[:-1],good+good,bytearray(good),relay(relay(good)),
                   frame(0x0d01,b'\x05\x08'+good),relay(QUERIES['build']),
                   frame(0x0403,struct.pack('<BBI',1,1,0x15000)),
                   frame(0x0403,struct.pack('<BBI',0,2,0x162f00)),
                   frame(0x0403,struct.pack('<BBI',0,1,0x244000)),
                   frame(0x0403,struct.pack('<BBI',0,1,0x15001)),
                   frame(0x0403,struct.pack('<BBI',0,0,0x15000)))
        for raw in malformed:
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                validate(raw)

    async def test_transport_rejects_before_send(self):
        client=SimpleNamespace(is_connected=True,write_gatt_char=AsyncMock())
        tx=SimpleNamespace(uuid=TX_UUID,properties=['write'])
        with self.assertRaises(ValueError):
            await send_readonly(client,tx,frame(0xffff))
        with self.assertRaises(ValueError):
            await send_readonly(client,SimpleNamespace(uuid='wrong',properties=['write']),QUERIES['identity'])
        client.write_gatt_char.assert_not_awaited()
        await send_readonly(client,tx,QUERIES['identity'])
        client.write_gatt_char.assert_awaited_once_with(tx,QUERIES['identity'],response=True)

    def test_no_other_direct_gatt_write_calls(self):
        root=Path(__file__).resolve().parents[1]
        locations=[]
        for path in (root/'airreps').rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node,ast.Attribute) and node.attr=='write_gatt_char':
                    locations.append(path.relative_to(root).as_posix())
        self.assertEqual(locations,['airreps/outbound_policy.py'])
