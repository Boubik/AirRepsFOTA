import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from airreps import virtual_journal as j
from airreps.virtual_update import run,SimulatedCrash,VirtualPair
from airreps.transaction_journal import canonical,chain,ZERO
from tests.test_virtual_update import PACKAGES,HASHES,DIRTY


class VirtualJournalTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'journal.jsonl'

    def test_complete_and_exclusive(self):
        result=run(PACKAGES,HASHES,DIRTY,'right',commit=True,journal_path=self.path)
        r=result['retained_journal']
        self.assertEqual(r['state'],'complete')
        self.assertEqual(r['confirmed_exchanges'],18)
        self.assertEqual(r['records_verified'],38)
        self.assertTrue(r['external_head_matches'])
        self.assertEqual(r['host_confirmed_commit_sides'],['left','right'])
        self.assertFalse(r['flash_allowed'])
        self.assertFalse(r['resume_allowed'])
        original=self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            run(PACKAGES,HASHES,DIRTY,'right',journal_path=self.path)
        self.assertEqual(self.path.read_bytes(),original)

    def test_lost_confirmation_and_pending(self):
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,journal_path=self.path,
              fault_at=17,fault='lost_after_apply')['retained_journal']
        self.assertEqual(r['state'],'failed')
        self.assertEqual(r['confirmed_exchanges'],16)
        self.assertEqual(r['pending_exchange']['stage'],'commit')
        self.assertTrue(r['host_outcome_ambiguous'])
        self.assertEqual(r['host_confirmed_commit_sides'],[])
        self.assertTrue(r['manual_review_required'])

    def test_all_crash_boundaries(self):
        self.assertEqual(j.exercise(run),dict(crash_cases=108,ambiguous_pending_cases=72,
            confirmed_boundary_cases=36,automatic_retries=0,actual_device_verified=False,
            flash_allowed=False))

    def test_torn_changed_and_truncated_valid_suffix(self):
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,journal_path=self.path)['retained_journal']
        raw=self.path.read_bytes()
        self.path.write_bytes(raw[:-1])
        with self.assertRaisesRegex(ValueError,'torn'):
            j.inspect(self.path)
        self.path.write_bytes(raw.replace(b'"stage":"commit"',b'"stage":"erase"',1))
        with self.assertRaisesRegex(ValueError,'chain'):
            j.inspect(self.path)
        self.path.write_bytes(b''.join(raw.splitlines(keepends=True)[:-1]))
        self.assertEqual(j.inspect(self.path)['state'],'interrupted_between_exchanges')
        with self.assertRaisesRegex(ValueError,'external expectation'):
            j.inspect(self.path,expected_head=r['retained_head_sha256'])

    def test_rechained_wrong_order_rejected(self):
        run(PACKAGES,HASHES,DIRTY,'left',journal_path=self.path)
        rows=[json.loads(line) for line in self.path.read_bytes().splitlines()]
        rows[0]['payload']['plan'][0]['stage']='commit'
        previous=ZERO
        raw=[]
        for i,row in enumerate(rows):
            record=chain(i,previous,row['kind'],row['payload'])
            raw.append(canonical(record)+bytes((10,)))
            previous=record['sha256']
        self.path.write_bytes(b''.join(raw))
        with self.assertRaisesRegex(ValueError,'plan order'):
            j.inspect(self.path)

    def test_persist_before_apply_and_fail_closed_on_io_error(self):
        # The header is written, then failure occurs before first apply.
        with patch.object(j.Journal,'begin',side_effect=OSError('disk full')),patch.object(VirtualPair,'apply') as apply:
            with self.assertRaisesRegex(OSError,'disk full'):
                run(PACKAGES,HASHES,DIRTY,'left',journal_path=self.path)
            apply.assert_not_called()
        r=j.inspect(self.path)
        self.assertEqual(r['confirmed_exchanges'],0)
        self.assertTrue(r['manual_review_required'])

    def test_filesystem_gate_retained(self):
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,needs_filesystem=True,
              journal_path=self.path)['retained_journal']
        self.assertEqual(r['state'],'complete')
        self.assertTrue(r['filesystem_blocks_commit'])
        self.assertTrue(r['manual_review_required'])
        self.assertEqual(r['host_confirmed_commit_sides'],[])

    def test_crash_after_last_confirmation_is_not_terminal_success(self):
        with self.assertRaises(SimulatedCrash):
            run(PACKAGES,HASHES,DIRTY,'left',commit=True,journal_path=self.path,
                crash_at=18,crash_point='after_confirm')
        r=j.inspect(self.path)
        self.assertEqual(r['host_confirmed_commit_sides'],['left','right'])
        self.assertEqual(r['state'],'interrupted_between_exchanges')
        self.assertTrue(r['manual_review_required'])
        self.assertFalse(r['resume_allowed'])

    def test_lab_cli_retains_and_inspects_journals(self):
        import io
        from contextlib import redirect_stdout,redirect_stderr
        from airreps.ex1562_lab import main
        root=self.path.parent/'retained'
        with patch('sys.argv',['ex1562-lab','--self-test','--journal-dir',str(root)]),redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(),0)
        result=json.loads(out.getvalue())
        self.assertEqual(result['virtual_journal_matrix']['crash_cases'],108)
        self.assertEqual(result['virtual_recovery_matrix']['cases'],30)
        self.assertEqual({p.name for p in root.iterdir()},{'agent-left.jsonl','agent-right.jsonl'})
        head=result['retained_virtual_nominal_runs'][0]['retained_journal']['retained_head_sha256']
        with patch('sys.argv',['ex1562-lab','--inspect-journal',str(root/'agent-left.jsonl'),
                              '--expected-head',head]),redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(),0)
        self.assertTrue(json.loads(out.getvalue())['external_head_matches'])
        with patch('sys.argv',['ex1562-lab','--self-test','--journal-dir',str(root)]),redirect_stderr(io.StringIO()):
            self.assertEqual(main(),1)

    def test_lab_inspection_of_incomplete_journal_signals_failure(self):
        import io
        from contextlib import redirect_stdout
        from airreps.ex1562_lab import main
        with self.assertRaises(SimulatedCrash):
            run(PACKAGES,HASHES,DIRTY,'left',commit=True,journal_path=self.path,
                crash_at=17,crash_point='after_apply')
        with patch('sys.argv',['ex1562-lab','--inspect-journal',str(self.path)]),redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(),1)
        r=json.loads(out.getvalue())
        self.assertTrue(r['manual_review_required'])
        self.assertFalse(r['resume_allowed'])

    def test_recompute_plan_with_exact_inputs(self):
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,journal_path=self.path)['retained_journal']
        self.assertTrue(r['plan_matches_supplied_inputs'])
        self.assertFalse(j.inspect(self.path)['plan_matches_supplied_inputs'])
        with self.assertRaisesRegex(ValueError,'input digest'):
            j.inspect(self.path,packages=PACKAGES,snapshots=dict(DIRTY,left=b'x'*len(DIRTY['left'])))
        # Even a valid re-chained journal can contain altered request digests.
        rows=[json.loads(line) for line in self.path.read_bytes().splitlines()]
        rows[0]['payload']['plan'][0]['request_sha256']='0'*64
        for row in rows[1:]:
            if row['kind'] in ('begin','confirm') and row['payload']['exchange']==1:
                row['payload']['request_sha256']='0'*64
        previous=ZERO
        raw=[]
        for i,row in enumerate(rows):
            record=chain(i,previous,row['kind'],row['payload'])
            raw.append(canonical(record)+bytes((10,)))
            previous=record['sha256']
        self.path.write_bytes(b''.join(raw))
        self.assertEqual(j.inspect(self.path)['state'],'complete')
        with self.assertRaisesRegex(ValueError,'plan differs from supplied inputs'):
            j.inspect(self.path,packages=PACKAGES,snapshots=DIRTY)
