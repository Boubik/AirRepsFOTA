import asyncio
import os
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from airreps.airreps_fota import (inspect, pair, compare, decode_query, probe, session,
                          SERVICE, RX, TX, BUILD_QUERY, SDK_QUERY, PARTITION_QUERY)

def frame(command,payload=b''):
    return b'\x05\x5b'+struct.pack('<H',len(payload)+2)+command[4:6]+payload

def find_s505_fixtures(root):
    """Select only the exact original S505 catalog filenames, never another model.

    Prefer the catalog version directory over other copies of the same name.
    Missing private packages are skipped by the caller; a selected invalid
    package must still fail the actual firmware integrity tests.
    """
    root=Path(root)
    files={}
    for version in ('153','190'):
        for side in ('left','right'):
            release=f'V310.6.505.{version}'
            name=f'S505_cc ultra_AB1562AE_{release}_{side}_FotaPackage.bin'
            preferred=root/release/name
            if preferred.is_file():
                files[version,side]=preferred
            else:
                matches=sorted(p for p in root.rglob(name) if p.is_file() and p.name==name)
                if matches:
                    files[version,side]=matches[0]
    return files


class FirmwareFixtureSelectionTests(unittest.TestCase):
    def test_ignores_other_models_and_prefers_catalog_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            name='S505_cc ultra_AB1562AE_V310.6.505.153_left_FotaPackage.bin'
            wrong=root/'AAA_other_V310.6.505.153_left_FotaPackage.bin'
            wrong.touch()
            (root/('copy_'+name)).touch()
            self.assertEqual(find_s505_fixtures(root),{})
            copy=root/name
            copy.touch()
            self.assertEqual(find_s505_fixtures(root),{('153','left'):copy})
            preferred=root/'V310.6.505.153'/name
            preferred.parent.mkdir()
            preferred.touch()
            self.assertEqual(find_s505_fixtures(root),{('153','left'):preferred})

    def test_missing_root_does_not_search_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(find_s505_fixtures(Path(tmp)/'missing'),{})


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        root=Path(os.environ.get('FOTA_FIXTURES','../AirFirmwareDL'))
        self.files=find_s505_fixtures(root)
    def get(self,v,s):
        if (v,s) not in self.files: self.skipTest(f'Firmware {v} {s} not present')
        return self.files[v,s]
    def test_both_versions_internal_identity(self):
        for v in ('153','190'):
            r=pair(self.get(v,'left'),self.get(v,'right'))
            self.assertEqual(r['side_difference_offsets'],[0x82b])
            self.assertEqual(r['left']['embedded_identity']['hardware'],'AB1562AE_ENC+')
            self.assertFalse(r['flash_allowed'])
    def test_renamed_package_rejected(self):
        l,r=self.get('153','left'),self.get('153','right')
        with tempfile.TemporaryDirectory() as tmp:
            fake=Path(tmp)/l.name; fake.write_bytes(r.read_bytes())
            with self.assertRaisesRegex(ValueError,'embedded side'): inspect(fake)
    def test_compare(self):
        r=compare(*(self.get(v,s) for v in ('153','190') for s in ('left','right')))
        self.assertEqual([s['address'] for s in r['sections'] if s['identical']],[0x1a6000]*2)
        self.assertFalse(r['flash_allowed'])
    def test_mixed_versions(self):
        with self.assertRaisesRegex(ValueError,'versions differ'): pair(self.get('153','left'),self.get('190','right'))

class FakeClient:
    def __init__(self, replies=None):
        self.services=self; self.is_connected=True; self.writes=[]; self.stopped=False
        self.replies=replies if replies is not None else {
            BUILD_QUERY:frame(BUILD_QUERY,b'\0'*25+b'AB1562E_SDK\0'+b'2023/10/30 12:21:29\0'),
            SDK_QUERY:frame(SDK_QUERY),
            PARTITION_QUERY:frame(PARTITION_QUERY,struct.pack('<BHII',0,0,0x300000,0x180000))}
    def get_service(self,uuid):
        return self if uuid==SERVICE else None
    def get_characteristic(self,uuid):
        return types.SimpleNamespace(uuid=uuid,properties=['notify'] if uuid==RX else ['write'])
    async def start_notify(self,rx,callback): self.callback=callback
    async def stop_notify(self,rx): self.stopped=True
    async def write_gatt_char(self,tx,data,response):
        assert tx.uuid==TX and response
        self.writes.append(data)
        reply=self.replies.get(data)
        if reply:
            self.callback(None,bytes.fromhex('055d0500d60c000064'))
            self.callback(None,reply[:20]); self.callback(None,reply[20:])

class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_inventory(self):
        c=FakeClient(); r=await session(c,('build','sdk','partition'),.1)
        self.assertEqual(c.writes,[BUILD_QUERY,SDK_QUERY,PARTITION_QUERY]); self.assertTrue(c.stopped)
        self.assertEqual(r['partition']['candidate_length'],0x180000)
    async def test_build_only(self):
        c=FakeClient(); await session(c,('build',),.1)
        self.assertEqual(c.writes,[BUILD_QUERY]); self.assertTrue(c.stopped)
    async def test_wrong_sdk_stops(self):
        c=FakeClient({BUILD_QUERY:frame(BUILD_QUERY,b'Other device')})
        with self.assertRaises(RuntimeError): await session(c,('build','sdk','partition'),.1)
        self.assertEqual(c.writes,[BUILD_QUERY]); self.assertTrue(c.stopped)
    async def test_timeout_stops(self):
        c=FakeClient(); del c.replies[SDK_QUERY]
        r=await session(c,('build','sdk','partition'),.01)
        self.assertIn('error',r['sdk']); self.assertNotIn('partition',r)
        self.assertEqual(c.writes,[BUILD_QUERY,SDK_QUERY]); self.assertTrue(c.stopped)
    async def test_connect_retry_and_scoped_discovery(self):
        calls=[]; c=FakeClient()
        class Conn:
            def __init__(self,device,**kw): calls.append(kw)
            async def __aenter__(self):
                if len(calls)==1: raise RuntimeError('disconnected during GATT discovery')
                return c
            async def __aexit__(self,*args): pass
        class Scan:
            @staticmethod
            async def discover(**kw): return [types.SimpleNamespace(address='abc',name='cc ultra')]
        module=types.SimpleNamespace(BleakClient=Conn,BleakScanner=Scan)
        with patch.dict(sys.modules,{'bleak':module}),patch('airreps.airreps_fota.asyncio.sleep',new=unittest.mock.AsyncMock()):
            r=await probe('abc',attempts=2)
        self.assertNotIn('services',calls[0]); self.assertEqual(calls[1]['services'],[SERVICE])
        self.assertEqual(c.writes,[BUILD_QUERY]); self.assertFalse(r['flash_allowed'])
    async def test_no_retry_after_query_failure(self):
        calls=[]; c=FakeClient({})
        class Conn:
            def __init__(self,device,**kw): calls.append(kw)
            async def __aenter__(self): return c
            async def __aexit__(self,*args): pass
        class Scan:
            @staticmethod
            async def discover(**kw): return [types.SimpleNamespace(address='abc',name='cc ultra')]
        with patch.dict(sys.modules,{'bleak':types.SimpleNamespace(BleakClient=Conn,BleakScanner=Scan)}):
            with self.assertRaises(RuntimeError): await probe('abc',reply_timeout=.01,attempts=3)
        self.assertEqual(len(calls),1); self.assertEqual(c.writes,[BUILD_QUERY])
    def test_invalid_partition(self):
        r=decode_query('partition',frame(PARTITION_QUERY,struct.pack('<BHII',1,0,0x300000,0x180000)))
        self.assertNotIn('candidate_start',r)
        r=decode_query('partition',frame(PARTITION_QUERY,b'\0'))
        self.assertEqual(r['status'],'unknown response layout')

if __name__=='__main__': unittest.main()
