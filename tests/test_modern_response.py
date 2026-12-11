import hashlib
import struct
import unittest

from airreps import modern_response as r
from airreps.fota_replay import synthetic_reply as legacy_page_reply
from airreps.outbound_policy import validate
from airreps.workspace_status import START,LENGTH,SECTOR
from airreps.ex1562_lab import model
from airreps.activation_model import phase_model


class ModernResponseTests(unittest.TestCase):
    def test_erase_request_fields_and_policy(self):
        for address in (START,START+LENGTH-SECTOR):
            for partner in (False,True):
                raw=r.erase_request(address,partner=partner)
                inner=raw[8:] if partner else raw
                self.assertEqual(inner[6:],struct.pack('<BBBII',1,255,0,address,SECTOR))
                self.assertEqual(inner[4:6],bytes.fromhex('0404'))
                self.assertEqual(int.from_bytes(inner[2:4],'little'),len(inner)-4)
                with self.assertRaises(ValueError):
                    validate(raw)
                self.assertFalse(r.erase_fixture_evidence(address,partner=partner)['transmitted'])
        for addr in (START-1,START+1,START+LENGTH,True):
            with self.assertRaises(ValueError):
                r.erase_request(addr)

    def test_all_statuses_both_routes(self):
        self.assertEqual(r.exercise(),dict(synthetic_status_cases=4096,
                         zero_status_cases=16,nonzero_status_cases=4080,
                         actual_device_verified=False,flash_allowed=False))

    def test_sdk_success_exceptions_are_not_confirmation(self):
        for stage in r.SUPPORTED:
            address=START if stage in ('erase','program') else None
            for partner in (False,True):
                for status in (0xd0,0xd1,0x15,0xff):
                    f=r.synthetic_reply(stage,partner=partner,address=address,status=status)
                    result=r.inspect_reply(f,stage,partner=partner,address=address)
                    self.assertEqual(result['sdk_status_class'],'success' if status in (0xd0,0xd1)
                                     else 'battery_low' if stage=='commit' and status==0x15 else 'error')
                    self.assertFalse(result['device_effect_verified'])
                    with self.assertRaisesRegex(ValueError,'Nonzero'):
                        r.confirm(f,stage,partner=partner,address=address)

    def test_bad_frames_rejected(self):
        for stage in r.SUPPORTED:
            address=START if stage in ('erase','program') else None
            for partner in (False,True):
                f=r.synthetic_reply(stage,partner=partner,address=address)
                self.assertTrue(r.confirm(f,stage,partner=partner,address=address)['synthetic_zero_status_confirmed'])
                raw=f[-1]
                faults=[(),f+(raw,),f[:-1]+(raw[:-1],),f[:-1]+(raw+bytes(1),),
                        f[:-1]+(raw[:4]+bytes((raw[4]^1,))+raw[5:],)]
                if partner:
                    faults.extend((f[1:],tuple(reversed(f)),(r.ACK[:-1]+bytes((255,)),raw)))
                for bad in faults:
                    with self.subTest(stage=stage,partner=partner,bad=bad),self.assertRaises(ValueError):
                        r.confirm(bad,stage,partner=partner,address=address)

    def test_wrong_addresses_and_reserved_fields(self):
        for stage,unit in (('erase',SECTOR),('program',256)):
            for partner in (False,True):
                f=r.synthetic_reply(stage,partner=partner,address=START)
                with self.assertRaisesRegex(ValueError,'address mismatch'):
                    r.confirm(f,stage,partner=partner,address=START+unit)
                raw=bytearray(f[-1]);raw[15 if partner else 7]=1
                with self.assertRaises(ValueError):
                    r.confirm(f[:-1]+(bytes(raw),),stage,partner=partner,address=START)

    def test_program_fixture_parity_and_reset_unknown(self):
        for partner in (False,True):
            self.assertEqual(tuple(legacy_page_reply(START,partner=partner)),
                             r.synthetic_reply('program',partner=partner,address=START))
        with self.assertRaises(ValueError):
            r.synthetic_reply('detach_reset')
        self.assertFalse(r.observations()['reset_response_modeled'])

    def test_integrated_erase_control_and_activation_evidence(self):
        packages={'left':b'A'*4096,'right':b'B'*4096}
        hashes={s:hashlib.sha256(v).hexdigest() for s,v in packages.items()}
        for agent in packages:
            t=model(packages,hashes,agent,scenarios=dict.fromkeys(packages,'dirty'))
            self.assertTrue(t['synthetic_transfer_complete'])
            for e in t['erase_models'].values():
                self.assertEqual(e['synthetic_erase_fixture_count'],e['confirmed_erase_sectors'])
                self.assertEqual(len(e['synthetic_erase_fixture_digest_chain']),64)
            controls=[row for row in t['modeled_prefix'] if 'offline_request_fixture' in row]
            self.assertEqual(len(controls),10)
            self.assertTrue(all(row['synthetic_response_fixture']['synthetic_zero_status_confirmed'] for row in controls))
            c=phase_model(t,phase='commit')
            reset=phase_model(t,phase='reset',prior_commit=c)
            self.assertTrue(c['synthetic_phase_complete'])
            self.assertTrue(all('synthetic_response_fixture' not in row for row in reset['completed_placeholders'] if row['stage']=='detach_reset'))
            self.assertFalse(reset['device_acknowledgements_verified'])
            self.assertFalse(reset['flash_allowed'])
