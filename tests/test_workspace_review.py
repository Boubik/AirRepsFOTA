import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from airreps.workspace_review import validate_map,compare_windows
from airreps.workspace_hash import WINDOWS,WIDE_SAMPLE,START,LENGTH,SECTOR
from airreps.workspace_map_progress import MapProgress
from tests.test_workspace_map_progress import inputs,REFS,BLANK


class WorkspaceReviewTests(unittest.TestCase):
    def test_map_rebuild_and_tamper(self):
        initial,sides,cal=inputs()
        for i,s in enumerate(initial[0]):
            sides[s]['role']='agent' if i==0 else 'partner'
        cal['route_binding_verified']=True
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'map'
            p=MapProgress(root,REFS,sides,WINDOWS,WIDE_SAMPLE)
            for side in sides:
                for address in WINDOWS:
                    p.save(side,address,BLANK,sides[side]['role'])
            report=dict(information_complete=True,reference_binding_verified=True,phase='complete',
                        flash_allowed=False,reference_identity_sha256=REFS,sides=sides,reconnects=0,
                        available_destinations={'matches_partner_found_trace':True},
                        battery=dict(route_binding_verified=True,agent_side='right',partner_side='left',
                                     role_0_percent_samples=[100,100],partner_role_0_percent_samples=[100,100]),
                        workspace_hash=cal,workspace_hash_map=p.snapshot())
            report['workspace_hash_map']['current_session_final_binding_verified']=True
            result=validate_map(report,root,REFS)
            self.assertTrue(result['all_windows_match_erased_digest'])
            self.assertEqual(result['covered_bytes_per_side'],LENGTH)
            report['workspace_hash_map']['sides']['left']['windows'][0]['sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'differs from checkpoint'):
                validate_map(report,root,REFS)

    def test_erased_and_target_digests(self):
        package=b'x'*256+b'\xff'*(2*SECTOR-256)
        rows=[dict(address=hex(a),length=WIDE_SAMPLE,sha256=BLANK) for a in WINDOWS]
        r=compare_windows(package,rows)
        self.assertEqual(r['historical_sector_classification'],
                         dict(historical_matches_target=1,historical_erased_needs_program=1,unknown_or_conflicting=0))
        self.assertEqual(r['estimated_program_pages_in_observed_erased_nonmatching_sectors'],1)
        self.assertFalse(r['program_allowed'])
        rows[0]['sha256']=r['windows'][0]['expected_candidate_ff_tail_sha256']
        r=compare_windows(package,rows)
        self.assertTrue(r['all_windows_match_candidate_ff_tail'])
        self.assertEqual(r['historical_sector_classification']['historical_matches_target'],2)
        self.assertFalse(r['live_skip_allowed'])
        rows[0]['sha256']='0'*64
        self.assertEqual(compare_windows(package,rows)['historical_sector_classification']['unknown_or_conflicting'],2)

    def test_overlapping_tail_does_not_double_count_or_skip_on_conflict(self):
        rows=[dict(address=hex(a),length=WIDE_SAMPLE,sha256=BLANK) for a in WINDOWS]
        package=b'x'*LENGTH
        r=compare_windows(package,rows)
        self.assertEqual(r['historical_sector_classification']['historical_erased_needs_program'],443)
        rows[-1]['sha256']=r['windows'][-1]['expected_candidate_ff_tail_sha256']
        r=compare_windows(package,rows)
        self.assertEqual(r['historical_sector_classification']['unknown_or_conflicting'],5)
        self.assertEqual(sum(r['historical_sector_classification'].values()),443)
