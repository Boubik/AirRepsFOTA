"""Offline integration tests; no BLE or device operations."""
import hashlib
import unittest

from airreps.fota_codec import padded_package
from airreps.fota_replay import replay
from airreps.integrated_replay import run
from airreps.workspace_compare import synthetic_snapshots
from airreps.workspace_status import SECTOR


PACKAGES={'left':b'L'*4097,'right':b'R'*4097}
HASHES={s:hashlib.sha256(b).hexdigest() for s,b in PACKAGES.items()}
SNAPSHOTS={s:synthetic_snapshots(b) for s,b in PACKAGES.items()}


class WorkspaceIntegrationTests(unittest.TestCase):
    def test_all_known_snapshot_combinations(self):
        names=('erased','matching_prefix','identical','dirty')
        expected={'erased':(0,17),'matching_prefix':(0,1),'identical':(0,0),'dirty':(2,17)}
        for agent in PACKAGES:
            for left in names:
                for right in names:
                    with self.subTest(agent=agent,left=left,right=right):
                        chosen={'left':left,'right':right}
                        r=run(PACKAGES,HASHES,agent,workspace_snapshots={
                            s:SNAPSHOTS[s][name] for s,name in chosen.items()})
                        self.assertTrue(r['simulation_complete'])
                        self.assertEqual(r['simulated_commits'],
                                         [next(s for s in PACKAGES if s!=agent),agent])
                        for side,name in chosen.items():
                            comparison=r['synthetic_workspace_comparisons'][side]
                            transfer=r['transfer_replays'][side]
                            erase,pages=expected[name]
                            self.assertEqual(comparison['modeled_erase_sectors'],erase)
                            self.assertEqual(transfer['confirmed_pages'],pages)
                            self.assertEqual(transfer['requests_attempted'],pages)
                            self.assertEqual(transfer['reconstructed_package_sha256'],HASHES[side])
                        self.assertFalse(r['flash_allowed'])
                        self.assertFalse(r['resume_verified'])

    def test_unknown_stops_without_programming_unknown_side(self):
        for agent in PACKAGES:
            for side in PACKAGES:
                current={s:SNAPSHOTS[s]['erased'] for s in PACKAGES}
                current[side]=None
                r=run(PACKAGES,HASHES,agent,workspace_snapshots=current)
                self.assertFalse(r['simulation_complete'])
                self.assertEqual(r['failure_stage'],dict(side=side,stage='compare_partition'))
                self.assertNotIn(side,r['transfer_replays'])
                self.assertNotIn(side,r['simulated_readback_sides'])
                self.assertEqual(r['simulated_commits'],[])
                self.assertFalse(r['flash_allowed'])

    def test_dirty_padding_requires_erase(self):
        current={s:SNAPSHOTS[s]['identical'] for s in PACKAGES}
        current['left']=current['left'][:-1]+b'\x00'
        r=run(PACKAGES,HASHES,'right',workspace_snapshots=current)
        self.assertTrue(r['simulation_complete'])
        self.assertEqual(r['synthetic_workspace_comparisons']['left']['modeled_erase_sectors'],1)
        self.assertEqual(r['transfer_replays']['left']['confirmed_pages'],1)
        self.assertEqual(r['transfer_replays']['right']['confirmed_pages'],0)

    def test_failure_on_remaining_page_is_not_resumed(self):
        current={s:SNAPSHOTS[s]['matching_prefix'] for s in PACKAGES}
        for agent in PACKAGES:
            for side in PACKAGES:
                r=run(PACKAGES,HASHES,agent,workspace_snapshots=current,
                      fault_side=side,fault='lost_after_apply',fault_at=1)
                self.assertFalse(r['simulation_complete'])
                self.assertEqual(r['failure_stage'],dict(side=side,stage='program'))
                self.assertEqual(r['transfer_replays'][side]['confirmed_pages'],0)
                self.assertEqual(r['simulated_commits'],[])
                self.assertEqual(r['automatic_retries'],0)
                self.assertTrue(r['requires_reconciliation'])

    def test_zero_transfer_still_checks_readback(self):
        current={s:SNAPSHOTS[s]['identical'] for s in PACKAGES}
        r=run(PACKAGES,HASHES,'left',workspace_snapshots=current,
              fault_side='right',fault='wrong_readback')
        self.assertFalse(r['simulation_complete'])
        self.assertEqual(r['transfer_replays']['right']['requests_attempted'],0)
        self.assertEqual(r['simulated_commits'],[])

    def test_unprepared_dirty_or_incomplete_rejected(self):
        for value in (b'X', b'\x00'*2*SECTOR):
            with self.assertRaises(ValueError):
                replay(PACKAGES['left'],prepared_workspace=value)
        with self.assertRaises(ValueError):
            run(PACKAGES,HASHES,'left',workspace_snapshots={'left':None})

    def test_blank_target_still_needs_clean_padding(self):
        package=b'\xff'*SECTOR
        result=replay(package,prepared_workspace=padded_package(package))
        self.assertTrue(result['simulated_readback_verified'])
        self.assertEqual(result['confirmed_pages'],0)
