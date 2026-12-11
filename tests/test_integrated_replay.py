import hashlib
import unittest
from unittest.mock import patch
from airreps.integrated_replay import run, validate_faults
from airreps.fota_plan import queue
from airreps.transaction_guard import Transaction
from dataclasses import replace

PACKAGES={'left':b'L'*4097,'right':b'R'*4097}
HASHES={s:hashlib.sha256(b).hexdigest() for s,b in PACKAGES.items()}


class IntegratedTests(unittest.TestCase):
    def test_both_roles(self):
        for agent in PACKAGES:
            r=run(PACKAGES,HASHES,agent)
            self.assertTrue(r['simulation_complete'])
            self.assertEqual(r['simulated_readback_sides'],['left','right'])
            self.assertEqual(r['simulated_commits'][-1],agent)
            self.assertEqual(r['stages_confirmed'],30)
            for side,data in r['transfer_replays'].items():
                self.assertEqual(data['confirmed_pages'],17)
                self.assertEqual(data['reconstructed_package_sha256'],HASHES[side])
            self.assertFalse(r['flash_allowed'])

    def test_fault_matrix(self):
        self.assertEqual(validate_faults()['cases_checked'],68)

    def test_swapped_packages_rejected(self):
        with self.assertRaisesRegex(ValueError,'Physical package digest mismatch'):
            run({'left':PACKAGES['right'],'right':PACKAGES['left']},HASHES,'left')

    def test_incomplete_replay_cannot_mark_integrity(self):
        r={'replay_complete':True,'simulated_readback_verified':True,
           'route':'agent','confirmed_pages':16,'expected_pages':17,'requests_attempted':17,
           'automatic_retries':0,'reconstructed_package_sha256':HASHES['left']}
        with patch('airreps.integrated_replay.replay',return_value=r):
            report=run(PACKAGES,HASHES,'left')
        self.assertFalse(report['simulation_complete'])
        self.assertEqual(report['simulated_readback_sides'],[])
        self.assertEqual(report['simulated_commits'],[])

    def test_wrong_readback_digest(self):
        r={'replay_complete':True,'simulated_readback_verified':True,
           'route':'agent','confirmed_pages':17,'expected_pages':17,'requests_attempted':17,
           'automatic_retries':0,'reconstructed_package_sha256':HASHES['right']}
        with patch('airreps.integrated_replay.replay',return_value=r):
            report=run(PACKAGES,HASHES,'left')
        self.assertFalse(report['simulation_complete'])
        self.assertEqual(report['simulated_commits'],[])

    def test_cancellation_between_mutations_needs_reconciliation(self):
        tx=Transaction(queue('left'),HASHES,'session')
        while tx.steps[tx.index][2]!='start_transaction':
            e=tx.begin()
            self.assertTrue(tx.accept(e))
        tx.cancel('timeout')
        r=tx.report()
        self.assertTrue(r['requires_reconciliation'])
        self.assertFalse(r['ambiguous_mutation'])
        self.assertFalse(r['resume_verified'])

    def test_completed_model_not_reopened_by_late_cancel(self):
        tx=Transaction(queue('left'),HASHES,'session')
        for _ in tx.steps:
            e=tx.begin()
            self.assertTrue(tx.accept(replace(e,package_sha256=HASHES[e.side])
                                      if e.stage=='check_integrity' else e))
        before=tx.report()
        self.assertFalse(tx.cancel('timeout'))
        self.assertEqual(tx.report(),before)
