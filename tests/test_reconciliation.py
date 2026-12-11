"""Regression checks for offline reconciliation; no real device identifiers."""
from dataclasses import replace
import hashlib
import unittest

from airreps.integrated_replay import run
from airreps.reconciliation import Sample, assess, classify_workspace, exercise
from airreps.workspace_compare import synthetic_snapshots


PACKAGES={'left':b'L'*4097,'right':b'R'*4097}
HASHES={s:hashlib.sha256(data).hexdigest() for s,data in PACKAGES.items()}
IDS={s:'synthetic-'+s for s in PACKAGES}
PREVIOUS=run(PACKAGES,HASHES,'left',control_fault=('left','commit','lost'))
SAMPLES=[Sample('synthetic-new',IDS[s],s,'partner' if s=='left' else 'agent',
                'original',synthetic_snapshots(data)['identical'])
         for s,data in PACKAGES.items()]


class ReconciliationTests(unittest.TestCase):
    def assess(self,first,second,previous=PREVIOUS):
        return assess(PACKAGES,HASHES,IDS,previous,first,second)

    def test_scenario_matrix(self):
        r=exercise()
        self.assertEqual(r['cases_checked'],96)
        self.assertFalse(r['flash_allowed'])

    def test_role_swap_preserves_physical_commit_history(self):
        r=self.assess(SAMPLES,list(reversed(SAMPLES)))
        self.assertTrue(r['observations_consistent'])
        self.assertTrue(r['agent_changed'])
        self.assertEqual(r['prior_confirmed_commits'],['right'])
        self.assertTrue(r['prior_commit_outcome_ambiguous'])
        self.assertEqual(r['classification'],'commit_outcome_unresolved')
        self.assertFalse(r['recovery_verified'])

    def test_missing_peer_and_wrong_identity(self):
        for second,reason in ((SAMPLES[:1],'missing_or_invalid_pair'),
                              ([replace(SAMPLES[0],identity=IDS['right']),SAMPLES[1]],'identity_mismatch')):
            r=self.assess(SAMPLES,second)
            self.assertEqual(r['reason'],reason)
            self.assertFalse(r['observations_consistent'])
            self.assertEqual(r['sides'],{})

    def test_stale_or_mixed_session(self):
        for session in ('integrated-model',''):
            stale=[replace(s,session=session) for s in SAMPLES]
            self.assertEqual(self.assess(stale,stale)['reason'],'invalid_or_stale_session')
        mixed=[SAMPLES[0],replace(SAMPLES[1],session='another-session')]
        self.assertEqual(self.assess(mixed,mixed)['reason'],'invalid_or_stale_session')

    def test_observation_changes_and_role_collision(self):
        for changed in ([replace(s,role='agent' if s.role=='partner' else 'partner') for s in SAMPLES],
                        [replace(SAMPLES[0],workspace=None),SAMPLES[1]],
                        [replace(SAMPLES[0],version='candidate'),SAMPLES[1]]):
            r=self.assess(SAMPLES,changed)
            self.assertEqual(r['reason'],'observations_changed')
            self.assertFalse(r['resume_verified'])
        bad=[replace(SAMPLES[0],role='agent'),SAMPLES[1]]
        self.assertEqual(self.assess(bad,bad)['reason'],'invalid_role_binding')

    def test_commit_prefix_and_failure_stage_must_match(self):
        for changes in (dict(simulated_commits=['left']),
                        dict(stages_confirmed=True),
                        dict(failure_stage=dict(side='right',stage='commit')),
                        dict(simulation_complete=True)):
            with self.assertRaises(ValueError):
                self.assess(SAMPLES,SAMPLES,dict(PREVIOUS,**changes))

    def test_workspace_observation_not_a_repair_plan(self):
        data=PACKAGES['left']
        for name,counts in (('unknown',(0,0,0,2)),('erased',(0,2,0,0)),
                            ('dirty',(0,0,2,0)),('matching_prefix',(1,1,0,0)),
                            ('identical',(2,0,0,0))):
            r=classify_workspace(data,synthetic_snapshots(data)[name])
            self.assertEqual(tuple(r[k] for k in ('matching','erased','other','unknown')),counts)
            self.assertEqual(r['all_target_bytes_match'],name=='identical')
        with self.assertRaises(ValueError):
            classify_workspace(data,b'L')

    def test_candidate_labels_do_not_prove_success(self):
        samples=[replace(s,version='candidate') for s in SAMPLES]
        r=self.assess(samples,samples)
        self.assertEqual(r['classification'],'both_candidate_labels_observed')
        self.assertFalse(r['live_transaction_verified'])
        self.assertFalse(r['flash_allowed'])
        self.assertFalse(r['resume_verified'])
