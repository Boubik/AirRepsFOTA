"""Journal-to-reconciliation integration, entirely synthetic and offline."""
from dataclasses import replace
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from airreps.fota_plan import queue
from airreps.integrated_replay import run
from airreps.reconciliation import Sample, assess, assess_journal
from airreps.transaction_journal import inspect
from airreps.workspace_compare import synthetic_snapshots

PACKAGES={'left':b'L'*4097,'right':b'R'*4097}
HASHES={s:hashlib.sha256(data).hexdigest() for s,data in PACKAGES.items()}
IDENTITIES={s:'synthetic-'+s for s in PACKAGES}


def samples(agent):
    return [Sample('synthetic-new-session',IDENTITIES[s],s,
                   'agent' if s==agent else 'partner','original',
                   synthetic_snapshots(data)['identical'])
            for s,data in PACKAGES.items()]


class JournalReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'transaction.jsonl'

    def reconcile(self,agent,**kwargs):
        a=samples(agent)
        return assess_journal(PACKAGES,HASHES,IDENTITIES,self.path,a,list(reversed(a)),**kwargs)

    def test_explicit_abort_agrees_with_in_memory_report(self):
        previous=run(PACKAGES,HASHES,'left',control_fault=('left','commit','lost'),
                     journal_path=self.path)
        fresh=samples('right')
        expected=assess(PACKAGES,HASHES,IDENTITIES,previous,fresh,fresh)
        r=self.reconcile('right')
        self.assertTrue(all(r[k]==v for k,v in expected.items()))
        self.assertEqual(r['journal_state'],'aborted')
        self.assertTrue(r['retained_commit_begin_unconfirmed'])
        self.assertEqual(r['prior_confirmed_commits'],['right'])

    def test_every_retained_prefix_and_both_reconnect_roles(self):
        for agent in PACKAGES:
            path=self.path.with_name(agent+'.jsonl')
            run(PACKAGES,HASHES,agent,journal_path=path)
            lines=path.read_bytes().splitlines(keepends=True)
            steps=queue(agent)
            for index,step in enumerate(steps):
                for pending in (False,True):
                    self.path.write_bytes(b''.join(lines[:1+2*index+int(pending)]))
                    for new_agent in PACKAGES:
                        r=self.reconcile(new_agent)
                        self.assertTrue(r['observations_consistent'])
                        self.assertEqual(r['agent_changed'],new_agent!=agent)
                        self.assertEqual(r['retained_next_unconfirmed_stage'],step)
                        self.assertEqual(r['retained_stage_begin_recorded'],pending)
                        self.assertEqual(r['retained_commit_begin_unconfirmed'],
                                         pending and step['stage']=='commit')
                        self.assertEqual(r['prior_confirmed_commits'],
                                         [x['side'] for x in steps[:index] if x['stage']=='commit'])
                        self.assertTrue(r['prior_commit_outcome_unproven'])
                        self.assertFalse(r['flash_allowed'])
                        self.assertFalse(r['resume_verified'])
                        self.assertFalse(r['recovery_verified'])

    def test_external_head_detects_valid_suffix_removal(self):
        run(PACKAGES,HASHES,'left',journal_path=self.path)
        j=inspect(self.path)
        head=j['retained_head_sha256']
        self.assertTrue(inspect(self.path,expected_head=head)['retained_head_matches_expected'])
        self.path.write_bytes(b''.join(self.path.read_bytes().splitlines(keepends=True)[:-1]))
        self.assertIsNone(self.reconcile('left')['retained_head_matches_expected'])
        with self.assertRaisesRegex(ValueError,'external expectation'):
            self.reconcile('left',expected_head=head)

    def test_matching_head_does_not_authenticate(self):
        run(PACKAGES,HASHES,'left',control_fault=('left','fota_start','lost'),
            journal_path=self.path)
        head=inspect(self.path)['retained_head_sha256']
        r=self.reconcile('left',expected_head=head)
        self.assertTrue(r['retained_head_matches_expected'])
        self.assertFalse(r['journal_authenticity_verified'])
        self.assertTrue(r['prior_commit_outcome_unproven'])

    def test_different_package_pair_is_rejected(self):
        run(PACKAGES,HASHES,'left',control_fault=('left','commit','lost'),journal_path=self.path)
        other={'left':b'Z'*4097,'right':PACKAGES['right']}
        hashes={s:hashlib.sha256(data).hexdigest() for s,data in other.items()}
        fresh=samples('right')
        with self.assertRaisesRegex(ValueError,'package binding'):
            assess_journal(other,hashes,IDENTITIES,self.path,fresh,fresh)

    def test_corrupt_and_completed_journals_rejected(self):
        run(PACKAGES,HASHES,'left',journal_path=self.path)
        with self.assertRaisesRegex(ValueError,'already records'):
            self.reconcile('left')
        self.path.write_bytes(self.path.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            self.reconcile('left')

    def test_changed_observations_still_fail_closed(self):
        run(PACKAGES,HASHES,'left',control_fault=('right','commit','lost'),
            journal_path=self.path)
        fresh=samples('right')
        changed=[replace(fresh[0],version='candidate'),fresh[1]]
        r=assess_journal(PACKAGES,HASHES,IDENTITIES,self.path,fresh,changed)
        self.assertFalse(r['observations_consistent'])
        self.assertEqual(r['reason'],'observations_changed')
        self.assertFalse(r['resume_verified'])
