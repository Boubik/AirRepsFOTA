"""Mock hardware regressions for bounded multi-session workspace observation."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock,patch

from airreps.workspace_hash import scan_workspace,START,LENGTH,WINDOWS,WIDE_SAMPLE
from airreps.workspace_map_progress import MapProgress
from tests.test_fota_plan import RECORDS

BLANK=hashlib.sha256(b'\xff'*WIDE_SAMPLE).hexdigest()
REFS={'left':'1'*64,'right':'2'*64}


def inputs(order=('right','left')):
    initial=(order,('31.6.505.23',)*2)
    sides={s:dict(model='S505_cc ultra',hardware='AB1562AE_ENC+',version='31.6.505.23',
                  state_hex='ffff',candidate_partitions=RECORDS) for s in order}
    calibration=dict(calibration_verified=True,sides={
        s:dict(role='partner' if i else 'agent',sampled_length=WIDE_SAMPLE,
               sampled_address=hex(START),workspace_sha256=BLANK,
               calibration_matches_checkpoint_and_live_read=True,repeat_matches=True)
        for i,s in enumerate(order)})
    return initial,sides,calibration


class MapBatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_resume_batches_with_role_swap_and_full_coverage(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'map'
            for run in range(9):
                initial,sides,cal=inputs(('right','left') if run%2==0 else ('left','right'))
                with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)) as binding, \
                     patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK)) as h:
                    r=await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root,batch_limit=6)
                self.assertEqual(r['observed_windows'],2+(run+1)*6)
                self.assertEqual(h.await_count,12)
                self.assertEqual(binding.await_count,18)
                self.assertEqual(r['digest_coverage_complete'],run==8)
                self.assertFalse(r['route_binding_verified'])
                self.assertFalse(r['live_freshness_verified'])
                self.assertFalse(r['flash_allowed'])
            self.assertEqual(r['covered_bytes_per_side'],LENGTH)
            self.assertEqual(r['observation_sessions'],9)
            self.assertTrue(r['all_windows_match_erased_digest'])

    async def test_disconnect_does_not_save_unbound_window(self):
        initial,sides,cal=inputs()
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'map'
            # First additional window fully verified; second loses final bind.
            with patch('airreps.workspace_hash.bind',new=AsyncMock(side_effect=[initial]*5+[ConnectionError('disconnected')])), \
                 patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK)):
                with self.assertRaises(ConnectionError):
                    await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root)
            p=MapProgress(root,REFS,sides,WINDOWS,WIDE_SAMPLE)
            self.assertEqual(p.count,3)
            self.assertIsNotNone(p.get('right',WINDOWS[1]))
            self.assertIsNone(p.get('left',WINDOWS[1]))
            with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)), \
                 patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK)) as h:
                result=await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root,batch_limit=1)
            self.assertEqual(result['observed_windows'],4)
            self.assertTrue(all(x.kwargs['partner'] for x in h.await_args_list))

    async def test_reject_changed_state_anchor_and_corruption(self):
        initial,sides,cal=inputs()
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'map'
            with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)), \
                 patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK)) as h:
                await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root,batch_limit=1)
                h.reset_mock()
                cal['sides']['left']['workspace_sha256']='0'*64
                with self.assertRaisesRegex(ValueError,'digest changed'):
                    await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root)
                h.assert_not_awaited()
                cal['sides']['left']['workspace_sha256']=BLANK
                sides['left']['state_hex']='0101'
                with self.assertRaisesRegex(ValueError,'state or layout changed'):
                    await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root)
                h.assert_not_awaited()
                sides['left']['state_hex']='ffff'
                path=root/'observations.json'
                path.write_bytes(path.read_bytes().replace(BLANK.encode(),b'0'*64))
                with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                    await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root)
                h.assert_not_awaited()

    async def test_fourteen_window_batches_and_short_tail(self):
        initial,sides,cal=inputs()
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'map'
            with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)) as binding, \
                 patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK)) as h:
                for bad in (0,15,True):
                    with self.assertRaisesRegex(ValueError,'Invalid workspace batch limit'):
                        await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root,batch_limit=bad)
                h.assert_not_awaited()
                for count,expected in ((14,16),(14,30),(14,44),(12,56)):
                    h.reset_mock()
                    binding.reset_mock()
                    r=await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root,batch_limit=14)
                    self.assertEqual(r['observed_windows'],expected)
                    self.assertEqual(h.await_count,2*count)
                    self.assertEqual(binding.await_count,3*count)
                self.assertTrue(r['digest_coverage_complete'])
                self.assertTrue(r['all_windows_match_erased_digest'])
                self.assertFalse(r['flash_allowed'])
                h.reset_mock()
                r=await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=root,batch_limit=14)
                h.assert_not_awaited()
                self.assertEqual(r['observed_windows'],56)

    async def test_default_ten_windows(self):
        initial,sides,cal=inputs()
        with TemporaryDirectory() as tmp:
            with patch('airreps.workspace_hash.bind',new=AsyncMock(return_value=initial)), \
                 patch('airreps.workspace_hash.read_hash',new=AsyncMock(return_value=BLANK)) as h:
                result=await scan_workspace(None,1,REFS,initial,sides,cal,progress_root=Path(tmp)/'map')
                self.assertEqual(result['observed_windows'],12)
                self.assertEqual(h.await_count,20)
