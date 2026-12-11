"""Offline erase failure model regression tests."""
import hashlib
import unittest

from airreps.erase_model import prepare, FAULTS
from airreps.integrated_replay import run, validate_erase_faults
from airreps.fota_codec import padded_package
from airreps.workspace_compare import synthetic_snapshots, ERASED
from airreps.workspace_status import SECTOR


class EraseModelTests(unittest.TestCase):
    def test_known_mixed_sectors(self):
        package=b'L'*(3*SECTOR)
        target=padded_package(package)
        snapshot=target[:SECTOR]+b'\x00'*SECTOR+ERASED
        memory,report=prepare(package,snapshot)
        self.assertEqual(memory,target[:SECTOR]+ERASED*2)
        self.assertEqual(report['confirmed_sector_indices'],[1])
        self.assertEqual(report['prepared_sha256'],hashlib.sha256(memory).hexdigest())
        self.assertTrue(report['preparation_complete'])

    def test_hidden_outcomes_are_indistinguishable(self):
        package=b'L'*(3*SECTOR)
        snapshot=b'\x00'*len(package)
        results=[prepare(package,snapshot,fault=f,fault_at=2) for f in FAULTS]
        self.assertTrue(all(r==results[0] for r in results))
        memory,report=results[0]
        self.assertIsNone(memory)
        self.assertEqual(report['confirmed_sector_indices'],[0])
        self.assertEqual(report['ambiguous_sector_index'],1)
        self.assertIsNone(report['prepared_sha256'])
        self.assertFalse(report['preparation_complete'])

    def test_sparse_dirty_indices(self):
        package=b'L'*(3*SECTOR)
        snapshot=b'\x00'*SECTOR+ERASED+b'\x00'*SECTOR
        memory,report=prepare(package,snapshot,fault='lost_after_apply',fault_at=2)
        self.assertIsNone(memory)
        self.assertEqual(report['confirmed_sector_indices'],[0])
        self.assertEqual(report['ambiguous_sector_index'],2)

    def test_zero_erase_still_checks_snapshot(self):
        package=b'L'
        snapshot=padded_package(package)
        memory,report=prepare(package,snapshot)
        self.assertEqual(memory,snapshot)
        self.assertTrue(report['preparation_complete'])
        self.assertEqual(report['confirmed_erase_sectors'],0)
        with self.assertRaises(ValueError):
            prepare(package,snapshot,fault='lost_before_apply',fault_at=1)

    def test_invalid_input_rejected(self):
        for snapshot in (None,b'x',bytearray(SECTOR)):
            with self.assertRaises(ValueError):
                prepare(b'L',snapshot)
        for fault,at in ((None,1),('unknown',1),('lost_before_apply',0),
                         ('lost_before_apply',True),('lost_before_apply',2)):
            with self.assertRaises(ValueError):
                prepare(b'L',b'\x00'*SECTOR,fault=fault,fault_at=at)

    def test_integrated_fault_matrix(self):
        r=validate_erase_faults()
        self.assertEqual(r['cases_checked'],32)
        self.assertTrue(r['indistinguishable_host_outcomes'])
        self.assertFalse(r['flash_allowed'])

    def test_earlier_peer_evidence_preserved(self):
        packages={'left':b'L'*4097,'right':b'R'*4097}
        hashes={s:hashlib.sha256(b).hexdigest() for s,b in packages.items()}
        snapshots={s:synthetic_snapshots(b)['dirty'] for s,b in packages.items()}
        r=run(packages,hashes,'left',workspace_snapshots=snapshots,
              erase_fault=('right','power_loss_during_erase',2))
        self.assertEqual(r['simulated_readback_sides'],['left'])
        self.assertTrue(r['synthetic_erase_replays']['left']['preparation_complete'])
        self.assertFalse(r['synthetic_erase_replays']['right']['preparation_complete'])
        self.assertEqual(r['simulated_commits'],[])
        self.assertTrue(r['requires_reconciliation'])
