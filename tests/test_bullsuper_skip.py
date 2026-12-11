import unittest

from airreps.bullsuper_skip import evaluate,exercise,PINS,registrations
from airreps.bullsuper_factory import verify_methods

A=b'\xaa'*32
B=b'\xbb'*32


def context(**kwargs):
    fields=dict(last_expected=A,last_observed=A,last_diff=True,
                last_non_erased_address=4096,last_partition_address=4096,
                prefix_expected=B,prefix_observed=B,prefix_diff_flags=(True,True),
                replies_complete=True)
    fields.update(kwargs)
    return evaluate(**fields)


class PartialSkipTests(unittest.TestCase):
    def test_both_hashes_match_at_final_partition(self):
        r=context()
        self.assertEqual(r['sdk_skip_label'],'All_stages')
        self.assertFalse(r['last_diff_after'])
        self.assertEqual(r['prefix_diff_flags_after'],[False,False])
        self.assertTrue(r['normalized_evidence_complete'])
        self.assertFalse(r['actual_skip_allowed'])

    def test_mismatched_last_or_nonfinal_address(self):
        for kw in (dict(last_observed=B),dict(last_partition_address=8192)):
            r=context(**kw)
            self.assertEqual(r['sdk_skip_label'],'Erase_stages')
            self.assertEqual(r['prefix_diff_flags_after'],[False,False])

    def test_prior_diff_flag_is_not_set_on_mismatch(self):
        r=context(last_observed=B,last_diff=False)
        self.assertEqual(r['sdk_skip_label'],'All_stages')
        self.assertFalse(r['last_diff_after'])
        self.assertFalse(r['actual_skip_allowed'])
        self.assertTrue(r['prior_last_flag_conflicts_with_digest'])

    def test_prefix_mismatch_or_absent_prefix(self):
        r=context(prefix_observed=A)
        self.assertEqual(r['sdk_skip_label'],'Erase_stages')
        self.assertEqual(r['prefix_diff_flags_after'],[True,True])
        r=context(prefix_expected=None,prefix_observed=None,prefix_diff_flags=())
        self.assertEqual(r['sdk_skip_label'],'Erase_stages')

    def test_no_last_map_entry(self):
        r=context(last_expected=None,last_observed=None)
        self.assertEqual(r['sdk_skip_label'],'None')
        self.assertTrue(r['last_diff_after'])
        self.assertEqual(r['prefix_diff_flags_after'],[True,True])

    def test_missing_evidence_fails_closed(self):
        for kw in (dict(replies_complete=False),dict(last_observed=None),
                   dict(prefix_observed=None),dict(last_non_erased_address=None),
                   dict(last_partition_address=None),dict(prefix_diff_flags=())):
            r=context(**kw)
            self.assertIsNone(r['sdk_skip_label'])
            self.assertFalse(r['normalized_evidence_complete'])
            self.assertTrue(r['last_diff_after'])
            self.assertFalse(r['flash_allowed'])

    def test_invalid_types_and_inconsistent_fields(self):
        for kw in (dict(last_expected=b'x'),dict(last_expected=bytearray(A)),
                   dict(last_non_erased_address=-1),dict(last_partition_address=True),
                   dict(last_diff=1),dict(replies_complete=1),
                   dict(prefix_diff_flags=(1,)),dict(prefix_expected=None),
                   dict(last_expected=None)):
            with self.subTest(kw=kw),self.assertRaises(ValueError):
                context(**kw)

    def test_skip_registrations_do_not_remove_integrity_or_state(self):
        r=registrations()
        for role in ('agent','partner'):
            stages=r['stage_object_registrations'][role]
            self.assertEqual(stages['erase_status'],{'Compare_stages':('compare_partition',),
                                                      'CompareErase_stages':('compare_partition','erase')})
            self.assertEqual(stages['compare_partition'],{'Erase_stages':('erase',),
                                                          'All_stages':('erase','program')})
        self.assertTrue(r['integrity_and_state_not_registered_for_skip_here'])
        self.assertFalse(r['actual_skip_allowed'])

    def test_matrix_and_pins(self):
        r=exercise()
        self.assertEqual(r['synthetic_contexts'],128)
        self.assertEqual(r['sdk_label_counts'],
                         {'unknown':64,'None':32,'Erase_stages':29,'All_stages':3})
        self.assertFalse(r['actual_skip_allowed'])
        self.assertEqual(verify_methods([dict(signature=k,instruction_sha256=v)
                                         for k,v in PINS.items()],pins=PINS),10)
