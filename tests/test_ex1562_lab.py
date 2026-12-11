import hashlib
import unittest
from unittest.mock import patch
from airreps.ex1562_lab import model,exercise,merged_pins,main,diagnostic_protocol_crosscheck,exercise_storage_faults,storage_protocol_observations
from airreps.bullsuper_queue import queue

PACKAGES={'left':b'A'*4096+b'B'*512,'right':b'C'*4096+b'D'*512}
HASHES={s:hashlib.sha256(b).hexdigest() for s,b in PACKAGES.items()}


class Ex1562LabTests(unittest.TestCase):
    def test_nominal_integrity_and_placeholder_separation(self):
        for agent in PACKAGES:
            r=model(PACKAGES,HASHES,agent)
            self.assertTrue(r['synthetic_transfer_complete'])
            self.assertEqual(r['synthetic_integrity_sides'],['left','right'])
            self.assertEqual(r['synthetic_marker_sides'],['left','right'])
            for side,p in r['page_models'].items():
                self.assertEqual(p['route'],'agent' if side==agent else 'partner')
                self.assertEqual(p['reconstructed_package_sha256'],HASHES[side])
            self.assertTrue(any(s['evidence_kind']=='unexecuted_control_placeholder' for s in r['modeled_prefix']))
            for flag in ('control_stages_executed','actual_device_state_verified','modern_wire_protocol_verified',
                         'sdk_partial_skip_applied','commit_or_reset_executed','activation_verified',
                         'recovery_verified','flash_allowed'):
                self.assertFalse(r[flag])

    def test_identical_workspace_still_checks_integrity(self):
        r=model(PACKAGES,HASHES,'left',scenarios={'left':'identical','right':'identical'})
        self.assertTrue(r['synthetic_transfer_complete'])
        for side in PACKAGES:
            self.assertEqual(r['page_models'][side]['confirmed_pages'],0)
            self.assertTrue(r['page_models'][side]['simulated_readback_verified'])
        self.assertEqual(len(r['modeled_prefix']),len(queue('transfer','left')))

    def test_unknown_workspace_stops(self):
        r=model(PACKAGES,HASHES,'left',scenarios={'left':'erased','right':'unknown'})
        self.assertFalse(r['synthetic_transfer_complete'])
        self.assertEqual(r['failed_stage']['reason'],'unknown_synthetic_workspace')
        self.assertEqual(r['synthetic_integrity_sides'],['left'])
        self.assertIsNone(r['hypothetical_post_transfer_handler'])
        self.assertEqual(r['automatic_retries'],0)

    def test_filesystem_branch_is_not_full_update(self):
        r=model(PACKAGES,HASHES,'left',needs_filesystem=True)
        self.assertTrue(r['synthetic_transfer_complete'])
        self.assertIn('progress:partner=50',r['hypothetical_post_transfer_handler']['abstract_effects'])
        self.assertFalse(r['filesystem_transfer_modeled'])
        self.assertFalse(r['activation_verified'])

    def test_readback_failure_never_marks_failed_side(self):
        r=model(PACKAGES,HASHES,'left',program_fault_side='right')
        self.assertFalse(r['synthetic_transfer_complete'])
        self.assertEqual(r['failed_stage']['stage'],'program')
        self.assertNotIn('right',r['synthetic_marker_sides'])
        self.assertIsNone(r['hypothetical_post_transfer_handler'])

    def test_interruption_even_at_last_query_withholds_completion(self):
        n=len(queue('transfer','left'))
        r=model(PACKAGES,HASHES,'left',interrupt_at=n)
        self.assertEqual(len(r['modeled_prefix']),n-1)
        self.assertFalse(r['synthetic_transfer_complete'])
        self.assertIsNone(r['hypothetical_post_transfer_handler'])

    def test_bad_inputs(self):
        for kw in (dict(interrupt_at=0),dict(interrupt_at=True),
                   dict(program_fault_side='partner'),dict(needs_filesystem=1),
                   dict(scenarios={'left':'erased'})):
            with self.assertRaises(ValueError):
                model(PACKAGES,HASHES,'left',**kw)
        with self.assertRaises(ValueError):
            model(PACKAGES,dict(HASHES,left='0'*64),'left')

    def test_matrix(self):
        self.assertEqual(exercise(),dict(cases=216,synthetic_transfer_complete=64,stopped=152,
                                         flash_allowed=False))

    def test_union_pins(self):
        self.assertEqual(len(merged_pins()),123)
        with patch('airreps.ex1562_lab.settings.PINS',
                   {next(iter(merged_pins())):'0'*64}):
            with self.assertRaisesRegex(ValueError,'Conflicting'):
                merged_pins()

    def test_diagnostic_protocol_crosscheck(self):
        r=diagnostic_protocol_crosscheck()
        self.assertEqual(r['source_method_pins'],11)
        self.assertEqual({x['query']:x['command_id'] for x in r['rows']},
                         dict(battery='0x0cd6',version='0x1c07',tws_partition='0x1c00',state='0x1c04'))
        self.assertTrue(all(x['existing_direct_request_consistent'] and x['existing_relay_command_id_consistent'] for x in r['rows']))
        for flag in ('sdk_relay_wrapper_serialization_verified','sdk_response_parser_equivalence_verified','modern_integrity_profile_verified','modern_program_profile_verified','flash_allowed'):
            self.assertFalse(r[flag])

    def test_storage_evidence_is_not_wire_qualification(self):
        r=storage_protocol_observations()
        self.assertEqual(r['source_method_pins'],17)
        self.assertEqual(r['page_program']['sdk_status_values_marked_success'],['0x00','0xd0','0xd1'])
        self.assertFalse(r['page_program']['sdk_success_proves_data_written'])
        self.assertFalse(r['integrity']['host_readback_comparison_in_stage_observed'])
        self.assertFalse(r['modern_program_profile_verified'])
        self.assertFalse(r['modern_integrity_profile_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_all_storage_faults(self):
        self.assertEqual(exercise_storage_faults(),
                         dict(cases=104,stopped=104,automatic_retries=0,flash_allowed=False))

    def test_sdk_status_exceptions_remain_rejected_in_legacy_model(self):
        from airreps.fota_replay import synthetic_reply,confirmation
        from airreps.workspace_status import START
        for status in (0xd0,0xd1):
            for partner in (False,True):
                with self.assertRaises(ValueError):
                    confirmation(synthetic_reply(START,partner=partner,status=status),START,partner=partner)

    def test_erase_and_program_fault_exclusivity(self):
        with self.assertRaises(ValueError):
            model(PACKAGES,HASHES,'left',program_fault_side='left',
                  erase_fault_side='right',erase_fault='lost_before_apply')
        with self.assertRaises(ValueError):
            model(PACKAGES,HASHES,'left',program_fault='wrong_route')

    def test_self_test_cli_never_loads_apk(self):
        with patch('sys.argv',['ex1562-lab','--self-test']),patch('builtins.print'),patch(
                'airreps.ex1562_lab.exercise',return_value={'cases':216}),patch(
                'airreps.ex1562_lab.factory.source_check') as verify:
            self.assertEqual(main(),0)
            verify.assert_not_called()

    def test_source_only_uses_full_pin_union_no_firmware(self):
        import io
        import json
        from contextlib import redirect_stdout
        from pathlib import Path
        from airreps.bullsuper_queue import OFFER_SITES
        with patch('sys.argv',['ex1562-lab','--source-only','BullSuper.apk']), \
             patch('airreps.ex1562_lab.factory.source_check',return_value={'matched_method_bodies':123}) as source, \
             patch('airreps.ex1562_lab.check') as fw, \
             patch('airreps.ex1562_lab.load_original') as archive, \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(),0)
        source.assert_called_once_with(Path('BullSuper.apk'),pins=merged_pins(),offer_sites=OFFER_SITES)
        fw.assert_not_called()
        archive.assert_not_called()
        report=json.loads(out.getvalue())
        self.assertEqual(report['framing_source_observations']['stage_getData_calls'],'RacePacket.getRaw()')
        self.assertEqual(report['framing_source_observations']['scheduler_lock_timer_argument_ms'],20000)
        self.assertFalse(report['candidate_packages_checked'])
        self.assertFalse(report['backup_archive_checked'])
        self.assertFalse(report['live_protocol_verified'])
        self.assertFalse(report['flash_allowed'])

    def test_source_only_rejects_extra_input(self):
        import io
        for args in (['--source-only'],['--source-only','BullSuper.apk','archive.zip'],
                     ['--source-only','BullSuper.apk','--bundle','directory']):
            with patch('sys.argv',['ex1562-lab']+args), \
                 patch('sys.stderr',new=io.StringIO()), \
                 patch('airreps.ex1562_lab.factory.source_check') as verify:
                self.assertEqual(main(),1)
                verify.assert_not_called()

    def test_framing_pin_scope(self):
        from airreps.ex1562_lab import framing_observations,FRAMING_PINS
        r=framing_observations()
        self.assertEqual(len(FRAMING_PINS),9)
        self.assertTrue(r['shared_fota_mode_serializer_exists'])
        self.assertFalse(r['inspected_stage_uses_shared_fota_mode_serializer'])
        self.assertTrue(r['scheduler_lock_is_not_response_deadline'])
        self.assertFalse(r['runtime_transport_bytes_verified'])
        self.assertFalse(r['flash_allowed'])
