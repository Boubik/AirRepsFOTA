import hashlib
import json
import itertools
import unittest
from unittest.mock import patch

from airreps.bullsuper_states import (evaluate,state_value,source_check,APK_SHA256,
                                      BODY_HASHES,RESTORE,TRANSFER,RESET,FFFF,ACTIONS)
from airreps.sdk_compare import NEW


class BullSuperStateTests(unittest.TestCase):
    def test_base_paired_actions(self):
        for state,effects in ((RESTORE,['notify:RestoreNewFileSystem']),
                              (TRANSFER,['notify:TwsCommit','call:startTwsCommit']),
                              (RESET,['notify:Reset','call:startTwsReset']),
                              (FFFF,[])):
            r=evaluate(state,state,manager='base')
            self.assertEqual(r['abstract_effects'],effects)
            self.assertFalse(r['flash_allowed'])

    def test_base_flag_and_mixed_restore(self):
        for a,b in ((RESTORE,FFFF),(FFFF,RESTORE)):
            self.assertEqual(evaluate(a,b,manager='base')['abstract_effects'],['notify:StartFota'])
        self.assertEqual(evaluate(FFFF,FFFF,manager='base',flash_operation_allowed=True)['abstract_effects'],
                         ['notify:StartFota','notify:StartFota'])

    def test_ex_restore_branches(self):
        def effects(**kw):
            return evaluate(RESTORE,RESTORE,manager='ex',**kw)['abstract_effects']
        self.assertEqual(effects(),['notify:StartFota'])
        self.assertEqual(effects(reopen=True),['queue:StartTranscationRelay','queue:StartTranscation','notify:FotaComplete'])
        self.assertEqual(effects(needs_filesystem=True),['field:acting=StartFota'])
        self.assertEqual(effects(needs_filesystem=True,busy=True),['listener:RestoreNewFileSystem','notify:RestoreNewFileSystem'])
        self.assertEqual(effects(needs_filesystem=True,acting='StartFota'),['listener:RestoreNewFileSystem','notify:RestoreNewFileSystem'])

    def test_ex_ffff_requires_context(self):
        self.assertEqual(evaluate(FFFF,FFFF,manager='ex')['abstract_effects'],[])
        self.assertEqual(evaluate(FFFF,FFFF,manager='ex',acting='Reset')['abstract_effects'],['notify:FotaComplete'])
        self.assertEqual(evaluate(FFFF,FFFF,manager='ex',busy=True)['abstract_effects'],['notify:StartFota'])

    def test_ex_transfer_and_reset(self):
        for state,start_action in ((TRANSFER,'StartFota'),(RESET,'RestoreNewFileSystem')):
            self.assertEqual(evaluate(state,state,manager='ex',starting=True)['abstract_effects'],
                             ['field:starting=false','notify:'+start_action])
            self.assertEqual(evaluate(state,state,manager='ex')['abstract_effects'],
                             ['progress:partner=100','notifyTransferCompleted'])
        self.assertEqual(evaluate(TRANSFER,TRANSFER,manager='ex',needs_filesystem=True)['abstract_effects'],['progress:partner=50','notifyTransferCompleted'])

    def test_matrix_always_offline(self):
        count=0
        oracle=hashlib.sha256()
        for manager,a,b,flags,acting in itertools.product(
                ('base','ex'),(0,RESTORE,TRANSFER,RESET,FFFF),(0,RESTORE,TRANSFER,RESET,FFFF),
                itertools.product((False,True),repeat=5),ACTIONS):
            r=evaluate(a,b,manager=manager,acting=acting,**dict(zip(
                ('flash_operation_allowed','needs_filesystem','reopen','busy','starting'),flags)))
            for key in ('flash_allowed','actual_device_state_semantics_verified','manager_selection_verified','upgrade_path_verified','recovery_verified'):
                self.assertFalse(r[key])
            if a!=b:
                self.assertNotIn('call:startTwsCommit',r['abstract_effects'])
                self.assertNotIn('call:startTwsReset',r['abstract_effects'])
                self.assertNotIn('notify:FotaComplete',r['abstract_effects'])
            oracle.update((json.dumps([manager,a,b,list(flags),acting,r['abstract_effects']],
                                      separators=(',',':'))+'\n').encode())
            count+=1
        self.assertEqual(count,9600)
        # Independent restricted branch interpreter over the supplied APK, 2026-12-11.
        self.assertEqual(oracle.hexdigest(),'c579b527ad30bb5a08bb26eac36e17db5d7785969075ec58ac41c56a41d8a9d5')

    def test_raw_little_endian(self):
        self.assertEqual(state_value('1103'),TRANSFER)
        self.assertEqual(state_value('2203'),RESET)
        for raw in ('0x0311','031',' 01 ','xyz1',None):
            with self.assertRaises(ValueError):
                state_value(raw)

    def test_pinned_source(self):
        report=dict(apk_sha256=APK_SHA256,methods=[
            dict(signature=NEW+k,instruction_sha256=v) for k,v in BODY_HASHES.items()])
        with patch('airreps.bullsuper_states.collect',return_value=report):
            self.assertEqual(source_check(None)['matched_method_bodies'],7)
            report['methods'][0]['instruction_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'bodies differ'):
                source_check(None)
            report['apk_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'APK digest'):
                source_check(None)
