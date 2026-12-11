"""Retained evidence qualification is offline and never permits a write."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from airreps.ex1562_lab import qualify_bundle
from tests.test_diagnostic_bundle import evidence,seal

CHECKED=dict(target='V310.6.505.153',package_sha256={'left':'1'*64,'right':'2'*64})


def reports():
    r=evidence()
    link=r['link.json']
    link.update(requested_cycles=3,completed_cycles=3)
    first=link['cycles'][0]
    link['cycles']=[dict(first,index=i) for i in (1,2,3)]
    for name,timing in link['operation_timing'].items():
        timing['count']=1 if name=='initial_binding' else 3
    return r


class QualificationTests(unittest.TestCase):
    def run_bundle(self,r,*,complete=True,preflight=None):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'bundle'
            seal(root,r,complete=complete)
            result=dict(CHECKED,offline_cross_checks_pass=True,target_coverage_complete=True,
                        blockers=['recovery_unverified'])
            if preflight:
                result.update(preflight)
            with patch('airreps.combined_preflight.assess',return_value=result) as assess:
                out=qualify_bundle(root,'archive','left','right',CHECKED)
                assess.assert_called_once_with(r['probe.json'],r['info.json'],'archive','left','right')
                return out

    def test_complete_consistency_does_not_authorize_update(self):
        r=self.run_bundle(reports())
        self.assertTrue(r['offline_observations_consistent'])
        self.assertEqual(r['role_0_sample_summary']['agent'],
                         dict(count=5,minimum=90,maximum=91,spread=1))
        for key in ('flash_allowed','physical_power_verified','future_link_stability_verified',
                    'source_authenticity_verified','snapshot_freshness_verified','recovery_verified'):
            self.assertFalse(r[key])

    def test_link_cycle_changes_are_blockers(self):
        r=reports()
        r['link.json']['cycles'][1].update(destination_pattern_matches=False,
                                          agent_role_0_percent=70,partner_role_0_percent=85)
        out=self.run_bundle(r)
        self.assertFalse(out['offline_observations_consistent'])
        self.assertEqual(set(out['observation_blockers']),
                         {'link_destination_pattern_changed','agent_role_0_below_advisory_minimum',
                          'agent_role_0_spread_above_advisory_maximum',
                          'partner_role_0_spread_above_advisory_maximum'})

    def test_too_few_cycles_and_preflight_failure(self):
        out=self.run_bundle(evidence(),preflight={'offline_cross_checks_pass':False,
                                                'target_coverage_complete':False})
        self.assertEqual(out['observation_blockers'],
                         ['combined_preflight_cross_checks_failed','fewer_than_three_link_cycles'])
        self.assertFalse(out['target_coverage_complete'])

    def test_candidate_change_rejected(self):
        with self.assertRaisesRegex(ValueError,'Candidate changed'):
            self.run_bundle(reports(),preflight={'package_sha256':{'left':'0'*64,'right':'2'*64}})

    def test_incomplete_bundle_rejected(self):
        with self.assertRaisesRegex(ValueError,'Complete diagnostic bundle'):
            self.run_bundle(reports(),complete=False)

    def test_modified_bundle_rejected_before_preflight(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'bundle'
            seal(root,reports())
            (root/'link.json').write_text('{}')
            with patch('airreps.combined_preflight.assess') as assess:
                with self.assertRaisesRegex(ValueError,'digest'):
                    qualify_bundle(root,'archive','left','right',CHECKED)
                assess.assert_not_called()
