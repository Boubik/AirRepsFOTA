import hashlib
import unittest
from unittest.mock import patch

from airreps.combined_preflight import assess, missing_ranges
from tests.test_diagnostic_readiness import report


def fixtures():
    original={s:{0x14000:bytes([i])*4096,0x15000:b'x'*4096}
              for i,s in enumerate(('left','right'),1)}
    hashes={s:str(i)*64 for i,s in enumerate(original,1)}
    info=report()
    info['reference_identity_sha256']={s:hashlib.sha256(v[0x14000][0x800:0x900]).hexdigest()
                                       for s,v in original.items()}
    probe=dict(target_filename_version='V310.6.505.153',sides={
        s:dict(installed='31.6.505.23',state_hex='ffff',role=v['role'],
               package_bytes=4097,package_sha256=hashes[s],
               records=v['candidate_partitions'],
               proposed_backup_ranges=[dict(start=0x14000,length=8192)])
        for s,v in info['sides'].items()})
    firmware=dict(target='V310.6.505.153',package_sha256=hashes)
    return original,info,probe,firmware


class CombinedPreflightTests(unittest.TestCase):
    def evaluate(self,original,info,probe,firmware):
        with patch('airreps.combined_preflight.assess_probe',return_value=probe), \
             patch('airreps.combined_preflight.check',return_value=firmware), \
             patch('airreps.combined_preflight.load_original',return_value=original):
            return assess({},info,None,None,None)

    def test_consistent_evidence_not_flash_permission(self):
        r=self.evaluate(*fixtures())
        self.assertTrue(r['offline_cross_checks_pass'])
        self.assertTrue(r['target_coverage_complete'])
        self.assertTrue(r['information_reference_matches_archive'])
        self.assertEqual(r['sides']['left']['padded_package_bytes'],8192)
        self.assertFalse(r['snapshot_freshness_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_archive_gap_and_growth(self):
        self.assertEqual(missing_ranges([dict(start=10,length=20)],{12:b'a'*3,18:b'b'*9}),
                         [dict(start='0xa',length=2),dict(start='0xf',length=3),dict(start='0x1b',length=3)])
        original,info,probe,firmware=fixtures()
        probe['sides']['left']['proposed_backup_ranges'][0]['length']+=16384
        r=self.evaluate(original,info,probe,firmware)
        self.assertEqual(r['sides']['left']['uncovered_target_bytes'],16384)
        self.assertFalse(r['target_coverage_complete'])
        self.assertFalse(r['offline_cross_checks_pass'])

    def test_reference_mismatch_and_old_report(self):
        for value in (None,{'left':'wrong','right':'wrong'}):
            original,info,probe,firmware=fixtures()
            info['reference_identity_sha256']=value
            r=self.evaluate(original,info,probe,firmware)
            self.assertFalse(r['information_reference_matches_archive'])
            self.assertFalse(r['offline_cross_checks_pass'])

    def test_role_swap_between_sessions_is_not_mismatch(self):
        original,info,probe,firmware=fixtures()
        probe['sides']['left']['role']='partner'
        probe['sides']['right']['role']='agent'
        r=self.evaluate(original,info,probe,firmware)
        self.assertTrue(r['offline_cross_checks_pass'])
        self.assertFalse(r['snapshot_freshness_verified'])

    def test_state_mismatch_and_capacity(self):
        original,info,probe,firmware=fixtures()
        probe['sides']['left']['state_hex']='0000'
        probe['sides']['right']['package_bytes']=0x1bb001
        r=self.evaluate(original,info,probe,firmware)
        self.assertFalse(r['sides']['left']['captured_fields_match'])
        self.assertFalse(r['sides']['right']['known_workspace_fit'])
        self.assertFalse(r['offline_cross_checks_pass'])

    def test_candidate_digest_disagreement(self):
        original,info,probe,firmware=fixtures()
        firmware['package_sha256']=dict(left='9'*64,right='2'*64)
        with self.assertRaisesRegex(ValueError,'Candidate changed'):
            self.evaluate(original,info,probe,firmware)

    def test_pair_state_disagreement_even_when_each_capture_agrees(self):
        original,info,probe,firmware=fixtures()
        probe['sides']['left']['state_hex']='0311'
        info['sides']['left']['state_hex']='0311'
        r=self.evaluate(original,info,probe,firmware)
        self.assertTrue(all(x['captured_fields_match'] for x in r['sides'].values()))
        self.assertIn('paired_fota_states_differ',r['blockers'])
        self.assertFalse(r['offline_cross_checks_pass'])

    def test_pair_partition_disagreement_even_when_each_capture_agrees(self):
        import copy
        original,info,probe,firmware=fixtures()
        records=copy.deepcopy(probe['sides']['left']['records'])
        # Change only a field outside the workspace record; its fit remains valid.
        records[1]['candidate_length']-=4096
        probe['sides']['left']['records']=records
        info['sides']['left']['candidate_partitions']=records
        r=self.evaluate(original,info,probe,firmware)
        self.assertTrue(all(x['captured_fields_match'] for x in r['sides'].values()))
        self.assertIn('paired_partition_layouts_differ',r['blockers'])
        self.assertFalse(r['offline_cross_checks_pass'])
