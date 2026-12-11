import unittest
from airreps.virtual_update import VirtualPair,run,exercise,sha
from airreps.workspace_status import START,SECTOR
from airreps.fota_codec import PAGE,padded_package,encode_page
from airreps.modern_control import encode
from airreps.modern_response import erase_request

PACKAGES={'left':b'L'*PAGE,'right':b'R'*PAGE}
HASHES={s:sha(v) for s,v in PACKAGES.items()}
DIRTY={s:bytes(SECTOR) for s in PACKAGES}


class VirtualUpdateTests(unittest.TestCase):
    def test_nominal_transfer_then_optional_commit(self):
        for agent in PACKAGES:
            for bg in (False,True):
                for commit in (False,True):
                    r=run(PACKAGES,HASHES,DIRTY,agent,background=bg,commit=commit)
                    self.assertIsNone(r['failed'])
                    self.assertTrue(r['transfer_complete'])
                    self.assertEqual(r['virtual_commit_complete'],commit)
                    self.assertEqual(r['attempted_exchanges'],18 if commit else 14)
                    self.assertEqual(r['attempted_exchanges'],r['confirmed_exchanges'])
                    self.assertEqual(r['host_readback_sides'],['left','right'])
                    self.assertTrue(all(r['virtual_oracle']['memory_matches'].values()))
                    self.assertEqual(r['host_confirmed_commit_sides'],['left','right'] if commit else [])
                    for key in ('flash_allowed','actual_device_verified','activation_verified',
                                'reset_executed','recovery_verified','resume_allowed'):
                        self.assertFalse(r[key])

    def test_identical_and_erased_workspace(self):
        for initial,n in (({s:padded_package(v) for s,v in PACKAGES.items()},10),
                          ({s:bytes((255,))*SECTOR for s in PACKAGES},12)):
            r=run(PACKAGES,HASHES,initial,'left')
            self.assertIsNone(r['failed'])
            self.assertEqual(r['confirmed_exchanges'],n)
            self.assertTrue(r['transfer_complete'])

    def test_loss_before_after_apply_host_ambiguity(self):
        a=run(PACKAGES,HASHES,DIRTY,'left',commit=True,fault_at=17,fault='lost_before_apply')
        b=run(PACKAGES,HASHES,DIRTY,'left',commit=True,fault_at=17,fault='lost_after_apply')
        self.assertEqual({k:v for k,v in a.items() if k!='virtual_oracle'},
                         {k:v for k,v in b.items() if k!='virtual_oracle'})
        self.assertEqual(a['host_confirmed_commit_sides'],[])
        self.assertTrue(a['host_outcome_ambiguous'])
        self.assertEqual(b['virtual_oracle']['states']['right'],'committed')
        self.assertEqual(a['virtual_oracle']['states']['right'],'marked')

    def test_failed_transfer_blocks_commit_and_filesystem_blocks_commit(self):
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,fault_at=6,fault='wrong_readback')
        self.assertFalse(r['transfer_complete'])
        self.assertFalse(r['virtual_commit_complete'])
        self.assertFalse(any(x['phase']=='commit' for x in r['completed_stages']))
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,needs_filesystem=True)
        self.assertTrue(r['transfer_complete'])
        self.assertTrue(r['filesystem_blocks_commit'])
        self.assertFalse(r['virtual_commit_complete'])
        self.assertEqual(r['host_confirmed_commit_sides'],[])

    def test_device_enforces_state_and_own_memory(self):
        d=VirtualPair(PACKAGES,DIRTY,'left')
        for raw in (encode('commit'),erase_request(START),encode_page(START,b'L'*PAGE)):
            with self.assertRaises(ValueError):
                d.apply(raw)
        for stage in ('fota_start','start_transaction','unlock'):
            d.apply(encode(stage))
        with self.assertRaises(ValueError):
            d.apply(encode_page(START,b'L'*PAGE))
        d.apply(erase_request(START))
        d.apply(encode_page(START,b'X'*PAGE))
        with self.assertRaisesRegex(ValueError,'integrity rejected'):
            d.apply(encode('check_integrity'))
        with self.assertRaises(ValueError):
            d.apply(encode('write_state'))
        d.closed=True
        with self.assertRaises(ValueError):
            d.apply(encode('commit',partner=True))

    def test_invalid_context(self):
        for kw in (dict(fault_at=True,fault='duplicate'),dict(fault='unknown',fault_at=1),
                   dict(commit=1)):
            with self.assertRaises(ValueError):
                run(PACKAGES,HASHES,DIRTY,'left',**kw)
        with self.assertRaises(ValueError):
            run(PACKAGES,dict(HASHES,left='0'*64),DIRTY,'left')
        with self.assertRaises(ValueError):
            run(PACKAGES,HASHES,dict(DIRTY,left=b'x'),'left')
        r=run(PACKAGES,HASHES,DIRTY,'left',commit=True,fault='duplicate',fault_at=99)
        self.assertIsNotNone(r['failed'])
        self.assertFalse(r['virtual_commit_complete'])

    def test_fault_matrix(self):
        self.assertEqual(exercise(),dict(fault_cases=296,stopped=296,nominal_pairs=2,
                         automatic_retries=0,live_transport_implemented=False,flash_allowed=False))
