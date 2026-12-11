"""Persistent synthetic journal regression tests, no hardware access."""
from dataclasses import replace
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from airreps.fota_plan import queue
from airreps.integrated_replay import run
from airreps.transaction_guard import Transaction
from airreps.transaction_journal import Journal, inspect, canonical, chain

PACKAGES={'left':b'L'*4097,'right':b'R'*4097}
HASHES={s:hashlib.sha256(data).hexdigest() for s,data in PACKAGES.items()}


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.jsonl'

    def test_completed_integrated_replay(self):
        r=run(PACKAGES,HASHES,'left',journal_path=self.path)
        j=inspect(self.path)
        self.assertTrue(j['simulation_complete'])
        self.assertEqual(j['journal_state'],'complete')
        self.assertEqual(j['simulated_commits'],r['simulated_commits'])
        self.assertEqual(j['records_verified'],61)
        self.assertFalse(j['flash_allowed'])
        self.assertFalse(j['journal_authenticity_verified'])
        if os.name=='posix':
            self.assertEqual(self.path.stat().st_mode & 0o077,0)

    def test_aborted_integrated_replay(self):
        r=run(PACKAGES,HASHES,'left',control_fault=('left','commit','lost'),journal_path=self.path)
        j=inspect(self.path)
        for field in ('stages_confirmed','simulated_commits','ambiguous_mutation',
                      'requires_reconciliation','simulation_complete'):
            self.assertEqual(j[field],r[field])
        self.assertEqual(j['journal_state'],'aborted')
        self.assertTrue(j['requires_reconciliation'])
        self.assertIsNone(j['pending_stage'])

    def test_crash_at_all_stage_boundaries(self):
        for agent in PACKAGES:
            steps=queue(agent)
            for count in range(len(steps)):
                for pending in (False,True):
                    path=self.path.with_name(f'{agent}-{count}-{pending}.jsonl')
                    tx=Transaction(steps,HASHES,'integrated-model')
                    with Journal(path,agent,HASHES) as journal:
                        for _ in range(count):
                            event=tx.begin()
                            journal.begin(event)
                            if event.stage=='check_integrity':
                                event=replace(event,package_sha256=HASHES[event.side])
                            self.assertTrue(tx.accept(event))
                            journal.confirm(event)
                        if pending:
                            journal.begin(tx.begin())
                    r=inspect(path)
                    self.assertEqual(r['stages_confirmed'],count)
                    self.assertEqual(r['journal_state'],'interrupted_in_stage' if pending else 'interrupted_between_stages')
                    self.assertEqual(r['simulated_commits'],tx.committed)
                    self.assertEqual(r['pending_stage'] is not None,pending)
                    self.assertFalse(r['simulation_complete'])
                    self.assertFalse(r['resume_verified'])
                    self.assertFalse(r['flash_allowed'])
                    self.assertFalse(r['suffix_loss_detectable'])
                    if pending and steps[count]['stage']=='commit':
                        self.assertTrue(r['ambiguous_mutation'])

    def test_torn_modified_and_reordered_records(self):
        run(PACKAGES,HASHES,'left',journal_path=self.path)
        raw=self.path.read_bytes()
        lines=raw.splitlines(keepends=True)
        for bad in (raw[:-1],raw.replace(b'"battery"',b'"batterx"',1),
                    b''.join([lines[0],lines[2],lines[1]]+lines[3:]),
                    b''.join(lines[:2]+lines[3:]),raw+b'{}\n'):
            self.path.write_bytes(bad)
            with self.assertRaises(ValueError):
                inspect(self.path)

    def test_rehashed_wrong_stage_rejected(self):
        tx=Transaction(queue('left'),HASHES,'integrated-model')
        with Journal(self.path,'left',HASHES) as j:
            from dataclasses import asdict
            payload=asdict(tx.begin())
            payload['stage']='commit'
            j.append('begin',payload)
        with self.assertRaises(ValueError):
            inspect(self.path)

    def test_no_overwrite(self):
        self.path.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            run(PACKAGES,HASHES,'left',journal_path=self.path)
        self.assertEqual(self.path.read_bytes(),b'keep')

    def test_complete_suffix_loss_never_implies_resume(self):
        run(PACKAGES,HASHES,'right',journal_path=self.path)
        lines=self.path.read_bytes().splitlines(keepends=True)
        self.path.write_bytes(b''.join(lines[:-1]))
        r=inspect(self.path)
        self.assertEqual(r['journal_state'],'interrupted_in_stage')
        self.assertTrue(r['ambiguous_mutation'])
        self.assertFalse(r['suffix_loss_detectable'])
        self.assertFalse(r['resume_verified'])
