import hashlib
import unittest

from airreps import activation_model as activation
from airreps.ex1562_lab import model

PACKAGES={'left':b'L'*4096,'right':b'R'*4096}
HASHES={s:hashlib.sha256(v).hexdigest() for s,v in PACKAGES.items()}


class ActivationModelTests(unittest.TestCase):
    def test_crc_and_source_observations(self):
        r=activation.observations()
        self.assertEqual(r['source_method_pins'],9)
        self.assertTrue(r['crc']['one_shot_equivalence'])
        self.assertEqual(r['crc']['one_shot_vectors'],261)
        self.assertFalse(r['crc']['incremental_equivalence_verified'])
        self.assertEqual(r['commit_stage_battery_low_status'],'0x15')
        self.assertFalse(r['completion_callback_checks_installed_version'])
        self.assertFalse(r['flash_allowed'])

    def test_activation_matrix(self):
        self.assertEqual(activation.exercise(model),dict(
            interruption_cases=120,stopped=120,automatic_retries=0,
            actual_activation_verified=False,recovery_verified=False,flash_allowed=False))

    def test_incomplete_transfer_or_filesystem_requirement_blocks_commit(self):
        for t in (model(PACKAGES,HASHES,'left',interrupt_at=10),
                  model(PACKAGES,HASHES,'left',needs_filesystem=True)):
            r=activation.phase_model(t,phase='commit')
            self.assertFalse(r['prerequisites_met'])
            self.assertEqual(r['completed_placeholders'],[])
            self.assertFalse(r['flash_allowed'])

    def test_partial_commit_is_not_retried_or_reset(self):
        t=model(PACKAGES,HASHES,'right')
        r=activation.phase_model(t,phase='commit',fault_at=6,fault='lost')
        self.assertEqual(r['possible_effect_sides'],['left','right'])
        self.assertTrue(r['actual_effects_unresolved'])
        self.assertFalse(r['synthetic_phase_complete'])
        self.assertEqual(r['automatic_retries'],0)
        self.assertFalse(activation.phase_model(t,phase='reset',prior_commit=r)['prerequisites_met'])

    def test_even_full_phase_does_not_verify_actual_effects(self):
        t=model(PACKAGES,HASHES,'left')
        c=activation.phase_model(t,phase='commit')
        r=activation.phase_model(t,phase='reset',prior_commit=c)
        self.assertTrue(r['synthetic_phase_complete'])
        self.assertTrue(r['actual_effects_unresolved'])
        self.assertFalse(r['post_reset_version_verified'])
        self.assertFalse(r['device_acknowledgements_verified'])
        self.assertFalse(r['recovery_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_commit_from_different_role_not_accepted(self):
        a=model(PACKAGES,HASHES,'left')
        b=model(PACKAGES,HASHES,'right')
        c=activation.phase_model(a,phase='commit')
        self.assertFalse(activation.phase_model(b,phase='reset',prior_commit=c)['prerequisites_met'])

    def test_invalid_fault_arguments(self):
        t=model(PACKAGES,HASHES,'left')
        for kw in (dict(fault='lost'),dict(fault_at=0,fault='lost'),
                   dict(fault_at=True,fault='lost'),dict(fault_at=1,fault='unknown')):
            with self.assertRaises(ValueError):
                activation.phase_model(t,phase='commit',**kw)
