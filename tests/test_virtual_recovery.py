import unittest
from airreps import virtual_recovery as recovery
from airreps.virtual_update import run
from tests.test_virtual_update import PACKAGES,HASHES,DIRTY

ORIGINAL={'left':b'a'*256,'right':b'b'*256}
ORIGINAL_HASHES={s:recovery.sha(v) for s,v in ORIGINAL.items()}


class VirtualRecoveryTests(unittest.TestCase):
    def trial(self,**kwargs):
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,original_images=ORIGINAL,
              original_hashes=ORIGINAL_HASHES,**kwargs)
        return r['privileged_virtual_recovery_trial']

    def test_nominal_abstract_boot_and_restore(self):
        r=self.trial()
        self.assertEqual(r['boot_classification'],'both_virtual_candidates')
        self.assertNotEqual(r['pre_restore_installed_sha256'],ORIGINAL_HASHES)
        self.assertEqual(r['post_restore_installed_sha256'],ORIGINAL_HASHES)
        self.assertTrue(r['virtual_original_bytes_restored'])
        self.assertTrue(r['independent_restore_primitive_assumed'])
        for key in ('real_boot_rule_verified','real_reset_executed','hardware_recovery_verified',
                    'actual_device_verified','resume_allowed','flash_allowed'):
            self.assertFalse(r[key])

    def test_lost_commit_can_leave_mixed_images(self):
        r=self.trial(fault_at=17,fault='lost_after_apply')
        self.assertEqual(r['boot_classification'],'mixed_virtual_images')
        self.assertEqual(r['pre_restore_installed_sha256']['left'],ORIGINAL_HASHES['left'])
        self.assertNotEqual(r['pre_restore_installed_sha256']['right'],ORIGINAL_HASHES['right'])
        self.assertTrue(r['virtual_original_bytes_restored'])

    def test_restore_interruption_never_claims_completion(self):
        r=self.trial(recovery_fault_side='right')
        self.assertEqual(r['verified_restored_sides'],['left'])
        self.assertEqual(r['interrupted_restore_side'],'right')
        self.assertFalse(r['virtual_original_bytes_restored'])
        self.assertEqual(r['automatic_retries'],0)

    def test_bad_baseline_rejected_before_transaction(self):
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            run(PACKAGES,HASHES,DIRTY,'left',original_images=ORIGINAL,
                original_hashes=dict(ORIGINAL_HASHES,left='0'*64))
        with self.assertRaises(ValueError):
            run(PACKAGES,HASHES,DIRTY,'left',original_images=ORIGINAL)

    def test_recovery_matrix(self):
        self.assertEqual(recovery.exercise(run),dict(cases=30,virtual_restores_complete=10,
                         virtual_restores_interrupted=20,independent_restore_primitive_assumed=True,
                         hardware_recovery_verified=False,flash_allowed=False))
