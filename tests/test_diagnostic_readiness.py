import copy
import unittest

from airreps.diagnostic_readiness import evaluate


def report():
    records=[dict(selector=255,kind=0,unknown=0,candidate_start=0x244000,candidate_length=0x1bb000),
             dict(selector=255,kind=1,unknown=0,candidate_start=0x1a6000,candidate_length=0x9c000)]
    return dict(information_complete=True,reference_binding_verified=True,phase='complete',
                reconnects=0,available_destinations=dict(matches_partner_found_trace=True),
                sides={s:dict(role=r,model='S505_cc ultra',hardware='AB1562AE_ENC+',
                             version='31.6.505.23',state_hex='ffff',
                             candidate_partitions=copy.deepcopy(records))
                       for s,r in (('left','agent'),('right','partner'))},
                battery=dict(route_binding_verified=True,agent_side='left',partner_side='right',
                             role_0_percent_samples=[100,99],partner_role_0_percent_samples=[95,96]))


class DiagnosticReadinessTests(unittest.TestCase):
    def test_nominal_never_authorizes_flash(self):
        r=evaluate(report())
        self.assertTrue(r['diagnostic_observations_consistent'])
        self.assertTrue(r['role_0_advisory_pass'])
        for k in ('flash_allowed','physical_battery_mapping_verified','power_readiness_verified',
                  'fota_state_ready_verified','future_link_stability_verified','recovery_verified'):
            self.assertFalse(r[k])
        self.assertIn('fota_state_semantics_unverified',r['blockers'])

    def test_low_and_unstable_samples(self):
        x=report()
        x['battery']['role_0_percent_samples']=[79,81]
        x['battery']['partner_role_0_percent_samples']=[90,98]
        r=evaluate(x)
        self.assertFalse(r['role_0_advisory_pass'])
        self.assertIn('role_0_sample_below_advisory_threshold',r['blockers'])
        self.assertIn('role_0_sample_spread_above_advisory_threshold',r['blockers'])

    def test_invalid_or_unbound_battery(self):
        for values in ([True,99],[101,100],[90],None):
            x=report()
            x['battery']['role_0_percent_samples']=values
            r=evaluate(x)
            self.assertEqual(r['battery_route_samples'],{})
            self.assertFalse(r['role_0_advisory_pass'])
        x=report()
        x['battery']['agent_side']='right'
        self.assertFalse(evaluate(x)['role_0_advisory_pass'])

    def test_failed_collection_discards_positive_evidence(self):
        x=report()
        x['error']='interrupted'
        r=evaluate(x)
        self.assertFalse(r['known_identity_and_roles_observed'])
        self.assertFalse(r['candidate_layout_matches_profile'])
        self.assertFalse(r['role_0_advisory_pass'])
        self.assertEqual(r['battery_route_samples'],{})

    def test_reconnect_layout_and_destination(self):
        x=report()
        x['reconnects']=1
        x['sides']['left']['candidate_partitions'][0]['candidate_length']=0
        x['available_destinations']['matches_partner_found_trace']=False
        r=evaluate(x)
        for blocker in ('candidate_partition_layout_not_confirmed','known_destination_pattern_not_observed',
                        'no_reconnect_free_collection_evidence'):
            self.assertIn(blocker,r['blockers'])
        self.assertFalse(r['diagnostic_observations_consistent'])

    def test_empty_partial_report(self):
        r=evaluate({})
        self.assertFalse(r['diagnostic_observations_consistent'])
        self.assertFalse(r['flash_allowed'])
