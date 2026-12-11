import hashlib
import struct
import unittest
from unittest.mock import AsyncMock,patch

from airreps.workspace_hash import CALIBRATION,START,SECTOR,BLANK_SHA,request,decode,read_hash,sample
from airreps.workspace_status import RELAY_ACK
from tests.test_fota_plan import RECORDS
from tests.test_v03 import FakeClient

def reply(address,digest):
    return bytes.fromhex('055d2e0031040001ff00')+struct.pack('<II',address,SECTOR)+bytes.fromhex(digest)

def wrap(frame):
    return b'\x05\x5d'+struct.pack('<H',len(frame)+4)+b'\x01\x0d\x05\x07'+frame


class HashTests(unittest.IsolatedAsyncioTestCase):
    def test_request_exact_and_bounds(self):
        self.assertEqual(request(RECORDS,START).hex(),'055a0d00310401ff000040240000100000')
        self.assertEqual(request(RECORDS,START,partner=True).hex(),'055a1500010d0507055a0d00310401ff000040240000100000')
        with self.assertRaises(ValueError): request(RECORDS,START+SECTOR)
        with self.assertRaises(ValueError): request([],START)

    def test_reply_strict(self):
        r=reply(CALIBRATION,BLANK_SHA)
        self.assertEqual(decode(r,CALIBRATION),BLANK_SHA)
        for bad in (r[:-1],r+b'x',r[:6]+b'\xff'+r[7:]):
            with self.assertRaises(ValueError): decode(bad,CALIBRATION)
        with self.assertRaises(ValueError): decode(r,START)

    async def test_direct_and_relay(self):
        for partner in (False,True):
            cmd=request(RECORDS,START,partner=partner)
            r=reply(START,BLANK_SHA)
            c=FakeClient({cmd:RELAY_ACK+wrap(r) if partner else r})
            self.assertEqual(await read_hash(c,.5,RECORDS,START,partner=partner),BLANK_SHA)
            self.assertEqual(c.writes,[cmd])
            self.assertTrue(c.stopped)

    async def test_wrong_route_and_missing_ack(self):
        cmd=request(RECORDS,START,partner=True)
        r=reply(START,BLANK_SHA)
        for response in (r,wrap(r),RELAY_ACK+RELAY_ACK+wrap(r)):
            c=FakeClient({cmd:response})
            with self.assertRaises(ValueError): await read_hash(c,.5,RECORDS,START,partner=True)

    async def test_calibration_and_repeated_sample(self):
        initial=(('right','left'),('31.6.505.23',)*2)
        sides={s:{'candidate_partitions':RECORDS} for s in initial[0]}
        expected=hashlib.sha256(b'x'*SECTOR).hexdigest()
        m={'sha256':{s:expected for s in sides}}
        with patch('airreps.workspace_hash.check_block',return_value=m), \
             patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)) as binding, \
             patch('airreps.workspace_hash.read_pass',new=AsyncMock(return_value=b'x'*SECTOR)), \
             patch('airreps.workspace_hash.read_hash',new=AsyncMock(side_effect=[expected,BLANK_SHA,BLANK_SHA]*2)) as h:
            with self.assertLogs(level='INFO') as logs:
                r=await sample(None,1,{},initial,sides,'backups')
        self.assertEqual(binding.await_count,10)
        for n in range(1,7):
            self.assertIn(f'Hash {n}/6:', '\n'.join(logs.output))
        self.assertIn('final pair binding still required','\n'.join(logs.output) )
        self.assertTrue(r['calibration_verified'])
        self.assertFalse(r['workspace_complete'])
        self.assertFalse(r['flash_allowed'])
        self.assertEqual(r['sides']['right']['role'],'agent')
        self.assertEqual(r['sides']['left']['role'],'partner')
        self.assertTrue(r['sides']['right']['matches_erased_digest'])
        self.assertEqual(h.await_count,6)

    async def test_calibration_mismatch_stops_before_workspace(self):
        initial=(('right','left'),('31.6.505.23',)*2)
        sides={s:{'candidate_partitions':RECORDS} for s in initial[0]}
        m={'sha256':{s:hashlib.sha256(b'x'*SECTOR).hexdigest() for s in sides}}
        with patch('airreps.workspace_hash.check_block',return_value=m), \
             patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)), \
             patch('airreps.workspace_hash.read_pass',new=AsyncMock(return_value=b'x'*SECTOR)), \
             patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK_SHA)) as h:
            with self.assertRaisesRegex(ValueError,'Device hash differs'):
                await sample(None,1,{},initial,sides,'backups')
        self.assertEqual(h.await_count,1)

    async def test_inconsistent_workspace_stops(self):
        initial=(('right','left'),('31.6.505.23',)*2)
        sides={s:{'candidate_partitions':RECORDS} for s in initial[0]}
        expected=hashlib.sha256(b'x'*SECTOR).hexdigest()
        m={'sha256':{s:expected for s in sides}}
        with patch('airreps.workspace_hash.check_block',return_value=m), \
             patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)), \
             patch('airreps.workspace_hash.read_pass',new=AsyncMock(return_value=b'x'*SECTOR)), \
             patch('airreps.workspace_hash.read_hash',new=AsyncMock(side_effect=[expected,BLANK_SHA,expected])) as h:
            with self.assertRaisesRegex(ValueError,'samples differ'):
                await sample(None,1,{},initial,sides,'backups')
        self.assertEqual(h.await_count,3)

    async def test_timeout_distinguishes_ack_from_protocol_reply(self):
        c=FakeClient({})
        with self.assertRaisesRegex(TimeoutError,r'RACE reply timed out; chunks=0, frames=0, connected=True'):
            await read_hash(c,.01,RECORDS,CALIBRATION)
        self.assertEqual(c.writes,[request(RECORDS,CALIBRATION)])
        self.assertTrue(c.stopped)

    async def test_workspace_status_timeout_has_context(self):
        from airreps.workspace_status import read_status, request as status_request
        c=FakeClient({})
        with self.assertRaisesRegex(TimeoutError,r'Workspace status Agent: RACE reply timed out; chunks=0, frames=0, connected=True'):
            await read_status(c,.01,RECORDS)
        self.assertEqual(c.writes,[status_request(RECORDS)])
        self.assertTrue(c.stopped)

    async def test_large_fixed_range(self):
        from airreps.workspace_hash import LARGE_SAMPLE
        blank=hashlib.sha256(b'\xff'*LARGE_SAMPLE).hexdigest()
        response=bytes.fromhex('055d2e0031040001ff00')+struct.pack('<II',START,LARGE_SAMPLE)+bytes.fromhex(blank)
        for partner in (False,True):
            cmd=request(RECORDS,START,partner=partner,length=LARGE_SAMPLE)
            c=FakeClient({cmd:RELAY_ACK+wrap(response) if partner else response})
            self.assertEqual(await read_hash(c,.5,RECORDS,START,partner=partner,length=LARGE_SAMPLE),blank)
            self.assertEqual(c.writes,[cmd])
        with self.assertRaises(ValueError): decode(response,START)
        with self.assertRaises(ValueError): request(RECORDS,START,length=8192)

    async def test_large_calibration_uses_four_verified_checkpoints(self):
        from airreps.workspace_hash import LARGE_SAMPLE
        from airreps.range_backup import save_block
        from tempfile import TemporaryDirectory
        from pathlib import Path
        initial=(('right','left'),('31.6.505.23',)*2)
        sides={s:{'candidate_partitions':RECORDS} for s in initial[0]}
        refs={'left':'l','right':'r'}
        data=b''.join(bytes([i])*SECTOR for i in range(4))
        expected=hashlib.sha256(data).hexdigest()
        blank=hashlib.sha256(b'\xff'*LARGE_SAMPLE).hexdigest()
        with TemporaryDirectory() as tmp:
            for i in range(4):
                block=data[i*SECTOR:(i+1)*SECTOR]
                save_block(Path(tmp),CALIBRATION+i*SECTOR,refs,{s:block for s in sides},extended=True)
            with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)) as binding, patch('airreps.workspace_hash.read_pass',new=AsyncMock(return_value=data)) as read, patch('airreps.workspace_hash.read_hash',new=AsyncMock(side_effect=[expected,blank,blank]*2)) as h:
                result=await sample(None,1,refs,initial,sides,tmp,length=LARGE_SAMPLE)
                self.assertEqual(h.await_count,6)
                self.assertEqual(binding.await_count,10)
                self.assertEqual(len(read.await_args.kwargs['addresses']),64)
                self.assertTrue(all(x.kwargs['length']==LARGE_SAMPLE for x in h.await_args_list))
                self.assertTrue(all(x['sampled_length']==LARGE_SAMPLE and x['matches_erased_digest'] for x in result['sides'].values()))
                self.assertFalse(result['workspace_complete'])
                (Path(tmp)/f'{CALIBRATION+SECTOR:06x}'/'left.bin').write_bytes(b'z'*SECTOR)
                h.reset_mock()
                with self.assertRaises(ValueError):
                    await sample(None,1,refs,initial,sides,tmp,length=LARGE_SAMPLE)
                h.assert_not_awaited()

    async def test_wide_calibration_uses_existing_storage_limits(self):
        from airreps.workspace_hash import WIDE_SAMPLE
        from airreps.range_backup import save_block
        from tempfile import TemporaryDirectory
        from pathlib import Path
        initial=(('right','left'),('31.6.505.23',)*2)
        sides={s:{'candidate_partitions':RECORDS} for s in initial[0]}
        refs={'left':'l','right':'r'}
        data=b''.join(bytes([i])*SECTOR for i in range(16))
        expected=hashlib.sha256(data).hexdigest()
        blank=hashlib.sha256(b'\xff'*WIDE_SAMPLE).hexdigest()
        pieces=[data[i:i+16384] for i in range(0,len(data),16384)]
        with TemporaryDirectory() as tmp:
            for i in range(16):
                block=data[i*SECTOR:(i+1)*SECTOR]
                save_block(Path(tmp),CALIBRATION+i*SECTOR,refs,{s:block for s in sides},extended=True)
            with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)) as binding, patch('airreps.workspace_hash.read_pass',new=AsyncMock(side_effect=pieces*2)) as read, patch('airreps.workspace_hash.read_hash',new=AsyncMock(side_effect=[expected,blank,blank]*2)) as h:
                result=await sample(None,1,refs,initial,sides,tmp,length=WIDE_SAMPLE)
                self.assertEqual(h.await_count,6)
                self.assertEqual(binding.await_count,16)
                self.assertEqual(read.await_count,8)
                self.assertTrue(all(len(x.kwargs['addresses'])==64 for x in read.await_args_list))
                self.assertEqual([x.kwargs['addresses'][0] for x in read.await_args_list],
                                 list(range(CALIBRATION,CALIBRATION+WIDE_SAMPLE,16384))*2)
                self.assertTrue(all(x['sampled_length']==WIDE_SAMPLE and x['matches_erased_digest'] for x in result['sides'].values()))

    async def test_workspace_map_coverage_and_gate(self):
        from airreps.workspace_hash import WIDE_SAMPLE,WINDOWS,LENGTH,scan_workspace
        from airreps.outbound_policy import validate
        self.assertEqual(len(WINDOWS),28)
        self.assertEqual(WINDOWS[0],START)
        self.assertEqual(WINDOWS[-1]+WIDE_SAMPLE,START+LENGTH)
        self.assertTrue(all(0<b-a<=WIDE_SAMPLE for a,b in zip(WINDOWS,WINDOWS[1:])))
        blank=hashlib.sha256(b'\xff'*WIDE_SAMPLE).hexdigest()
        initial=(('right','left'),('31.6.505.23',)*2)
        sides={s:{'candidate_partitions':RECORDS} for s in initial[0]}
        calibration=dict(calibration_verified=True,sides={
            s:dict(role='partner' if i else 'agent',sampled_length=WIDE_SAMPLE,
                   sampled_address=hex(START),workspace_sha256=blank,
                   calibration_matches_checkpoint_and_live_read=True,repeat_matches=True)
            for i,s in enumerate(initial[0])})
        for partner in (False,True):
            for address in WINDOWS:
                self.assertEqual(validate(request(RECORDS,address,partner=partner,length=WIDE_SAMPLE)),'workspace_hash')
        with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)) as binding, patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=blank)) as h:
            with self.assertRaises(ValueError):
                await scan_workspace(None,1,{},initial,sides,{})
            h.assert_not_awaited()
            result=await scan_workspace(None,1,{},initial,sides,calibration)
            self.assertEqual(h.await_count,108)
            self.assertEqual(binding.await_count,162)
            self.assertEqual(result['covered_bytes_per_side'],LENGTH)
            self.assertTrue(result['digest_coverage_complete'])
            self.assertTrue(result['all_windows_match_erased_digest'])
            self.assertFalse(result['route_binding_verified'])
            self.assertFalse(result['workspace_independent_readback_verified'])
            self.assertFalse(result['flash_allowed'])
            h.reset_mock()
            h.side_effect=[blank,'0'*64]
            with self.assertRaisesRegex(ValueError,'samples differ'):
                await scan_workspace(None,1,{},initial,sides,calibration)
            self.assertEqual(h.await_count,2)
