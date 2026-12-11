import unittest
from dataclasses import replace
from airreps.fota_plan import queue
from airreps.transaction_guard import Transaction, exercise, CANCELLATIONS

HASHES={'left':'1'*64,'right':'2'*64}


class TransactionTests(unittest.TestCase):
    def make(self,agent='left'):
        return Transaction(queue(agent),HASHES,'synthetic-A')

    def advance(self,tx):
        e=tx.begin()
        if e.stage=='check_integrity':
            e=replace(e,package_sha256=HASHES[e.side])
        self.assertTrue(tx.accept(e))

    def test_both_roles_and_all_cancellations(self):
        for agent in HASHES:
            r=exercise(queue(agent),HASHES)
            self.assertTrue(r['success']['simulation_complete'])
            self.assertEqual(r['success']['simulated_commits'][-1],agent)
            self.assertEqual(r['cancellation_cases_checked'],30*len(CANCELLATIONS))
            self.assertFalse(r['success']['flash_allowed'])

    def test_wrong_event_fields(self):
        for field,value in [('session','stale'),('index',1),('role','partner'),
                            ('side','right'),('stage','commit'),('status',0xd1)]:
            tx=self.make()
            e=tx.begin()
            self.assertFalse(tx.accept(replace(e,**{field:value})))
            self.assertFalse(tx.accept(e))
            with self.assertRaises(ValueError): tx.begin()
            self.assertEqual(tx.report()['stages_confirmed'],0)

    def test_wrong_integrity_digest(self):
        tx=self.make()
        while tx.steps[tx.index][2]!='check_integrity':
            self.advance(tx)
        e=tx.begin()
        self.assertFalse(tx.accept(replace(e,package_sha256=HASHES['right'])))
        self.assertFalse(tx.report()['simulation_complete'])
        self.assertEqual(tx.report()['simulated_commits'],[])

    def test_two_outstanding_forbidden(self):
        tx=self.make()
        tx.begin()
        with self.assertRaises(ValueError): tx.begin()
        self.assertIsNotNone(tx.report()['terminal_reason'])

    def test_cancellation_after_partner_commit(self):
        tx=self.make()
        while not tx.committed:
            self.advance(tx)
        e=tx.begin()
        self.assertEqual(e.stage,'commit')
        self.assertEqual(e.role,'agent')
        tx.cancel('timeout')
        self.assertFalse(tx.accept(e))
        r=tx.report()
        self.assertTrue(r['ambiguous_mutation'])
        self.assertEqual(r['simulated_commits'],['right'])
        self.assertFalse(r['resume_verified'])

    def test_cancellation_during_program(self):
        tx=self.make()
        while tx.steps[tx.index][2]!='program':
            self.advance(tx)
        e=tx.begin()
        tx.cancel('agent_lost')
        self.assertFalse(tx.accept(e))
        self.assertTrue(tx.report()['ambiguous_mutation'])

    def test_reordered_commit_fails(self):
        steps=queue('left')
        steps[-1],steps[-2]=steps[-2],steps[-1]
        tx=Transaction(steps,HASHES,'session')
        for _ in steps[:-2]: self.advance(tx)
        with self.assertRaisesRegex(ValueError,'Commit order'):
            tx.begin()
        self.assertEqual(tx.report()['simulated_commits'],[])

    def test_duplicate_confirmation(self):
        tx=self.make()
        e=tx.begin()
        self.assertTrue(tx.accept(e))
        next_e=tx.begin()
        self.assertFalse(tx.accept(e))
        self.assertFalse(tx.accept(next_e))
