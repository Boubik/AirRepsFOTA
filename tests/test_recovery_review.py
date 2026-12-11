import copy
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
import io
import json

from airreps.airreps_fota import decode_query
from airreps.recovery_review import review,main
from tests.test_diagnostic_bundle import evidence,seal


def baseline():
    return evidence()['probe.json']


def wrap(inner):
    return bytes.fromhex('055d')+struct.pack('<H',len(inner)+4)+bytes.fromhex('010d0507')+inner


def set_version(report,name,version):
    v=version.encode('ascii')
    payload=bytes((0,1,255,len(v)))+v
    raw=bytes.fromhex('055d')+struct.pack('<H',len(payload)+2)+bytes.fromhex('071c')+payload
    report['queries'][name]=decode_query(name,wrap(raw) if name.endswith('_partner') else raw)


def swap_roles(report):
    q=report['queries']
    for name in ('identity','version','tws_partition','state'):
        a=bytes.fromhex(q[name]['inner_hex'])
        b=bytes.fromhex(q[name+'_partner']['inner_hex'])
        q[name]=decode_query(name,b)
        q[name+'_partner']=decode_query(name+'_partner',wrap(a))
    return report


class RecoveryReviewTests(unittest.TestCase):
    def test_original_pair_and_role_swap(self):
        a=baseline()
        r=review(a,a,swap_roles(copy.deepcopy(a)))
        self.assertEqual(r['classification'],'both_original_version_labels_observed')
        self.assertTrue(r['reported_identity_fields_match_baseline'])
        self.assertTrue(all(s['role_changed_between_captures'] for s in r['sides'].values()))
        for key in ('actual_physical_pair_verified','capture_independence_verified',
                    'live_freshness_verified','installed_image_integrity_verified',
                    'activation_verified','independent_recovery_verified','flash_allowed'):
            self.assertFalse(r[key])

    def test_expected_version_label_is_only_observation(self):
        a=baseline()
        b=copy.deepcopy(a)
        for name in ('version','version_partner'):
            set_version(b,name,'31.6.505.153')
        r=review(a,b,b,expected_version='31.6.505.153')
        self.assertEqual(r['classification'],'both_expected_version_labels_observed')
        self.assertFalse(r['activation_verified'])
        self.assertEqual(review(a,b,b)['classification'],'both_other_version_labels_observed')

    def test_mixed_versions_and_instability(self):
        a=baseline()
        b=copy.deepcopy(a)
        set_version(b,'version','31.6.505.153')
        self.assertEqual(review(a,b,b)['classification'],'mixed_version_labels')
        self.assertEqual(review(a,a,b)['classification'],'observations_changed')

    def test_changed_identity_metadata(self):
        a=baseline()
        b=copy.deepcopy(a)
        raw=bytearray.fromhex(b['queries']['identity']['inner_hex'])
        raw[9]^=1
        b['queries']['identity']=decode_query('identity',bytes(raw))
        self.assertEqual(review(a,b,b)['classification'],'reported_identity_fields_changed')

    def test_changed_partition_layout(self):
        a=baseline()
        b=copy.deepcopy(a)
        raw=bytearray.fromhex(b['queries']['tws_partition']['inner_hex'])
        raw[15]^=1
        b['queries']['tws_partition']=decode_query('tws_partition',bytes(raw))
        self.assertEqual(review(a,b,b)['classification'],'partition_layout_changed')

    def test_incomplete_or_modified_probe_is_rejected(self):
        a=baseline()
        b=copy.deepcopy(a)
        del b['queries']['state_partner']
        with self.assertRaisesRegex(ValueError,'Complete raw'):
            review(a,a,b)
        b=copy.deepcopy(a)
        b['queries']['version']['version']='31.6.505.153'
        with self.assertRaisesRegex(ValueError,'Raw and decoded'):
            review(a,b,b)
        with self.assertRaises(ValueError):
            review(a,a,a,expected_version='31.6.505.23')

    def test_cli_requires_distinct_files_and_complete_baseline(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            bundle=root/'bundle'
            seal(bundle,evidence())
            a=root/'a.json'
            b=root/'b.json'
            for p in (a,b):
                p.write_text(json.dumps(baseline()))
            with patch('sys.argv',['recovery-review',str(bundle),str(a),str(b)]),redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(),0)
            self.assertEqual(json.loads(out.getvalue())['classification'],'both_original_version_labels_observed')
            with patch('sys.argv',['recovery-review',str(bundle),str(a),str(a)]),patch('sys.stderr',new=io.StringIO()):
                self.assertEqual(main(),1)
