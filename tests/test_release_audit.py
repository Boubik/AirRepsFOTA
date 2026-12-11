"""Release-boundary regression checks, entirely offline."""
import ast
from pathlib import Path
import struct
import unittest

from airreps import modern_control,modern_response,virtual_update
from airreps.fota_codec import PAGE,encode_page
from airreps.outbound_policy import validate
from airreps.workspace_status import START,LENGTH,SECTOR
from tests.test_outbound_policy import frame,relay


class ReleaseAuditTests(unittest.TestCase):
    def test_all_empty_payload_ids_direct_and_relay(self):
        # Exhaustive command-ID coverage for minimal frames only. This is
        # not a proof about arbitrary payloads or firmware-side behavior.
        allowed=set()
        for cid in range(65536):
            for partner in (False,True):
                raw=frame(cid)
                if partner:
                    raw=relay(raw)
                try:
                    kind=validate(raw)
                except ValueError:
                    continue
                self.assertEqual(kind,'diagnostic')
                allowed.add((cid,partner))
        self.assertEqual(allowed,{(0x1e08,False),(0x0301,False),(0x0d00,False)})

    def test_all_mutation_fixtures_remain_rejected(self):
        for partner in (False,True):
            frames=[modern_control.encode(stage,partner=partner)
                    for stage in modern_control.PROFILE_1562]
            for addr in (START,START+LENGTH-SECTOR):
                frames.append(modern_response.erase_request(addr,partner=partner))
            for addr in (START,START+LENGTH-PAGE):
                frames.append(encode_page(addr,b'x'*PAGE,partner=partner))
            for raw in frames:
                with self.assertRaises(ValueError):
                    validate(raw)

    def test_full_capacity_virtual_pair_sparse_edges(self):
        packages={'left':b'L'*PAGE+b'\xff'*(LENGTH-2*PAGE)+b'l'*PAGE,
                  'right':b'R'*PAGE+b'\xff'*(LENGTH-2*PAGE)+b'r'*PAGE}
        hashes={s:virtual_update.sha(v) for s,v in packages.items()}
        # Dirty first and last sectors, blank middle. Exercises the final
        # allowed sector/page as well as the first and omitted blank pages.
        snapshots={s:bytes(SECTOR)+b'\xff'*(LENGTH-2*SECTOR)+bytes(SECTOR)
                   for s in packages}
        for agent in packages:
            r=virtual_update.run(packages,hashes,snapshots,agent,commit=True)
            self.assertIsNone(r['failed'])
            self.assertTrue(r['virtual_commit_complete'])
            self.assertEqual(r['confirmed_exchanges'],22)
            self.assertTrue(all(r['virtual_oracle']['memory_matches'].values()))
            self.assertFalse(r['flash_allowed'])
        with self.assertRaises(ValueError):
            virtual_update.run(dict(packages,left=packages['left']+b'x'),
                dict(hashes,left=virtual_update.sha(packages['left']+b'x')),snapshots,'left')

    def test_virtual_modules_have_no_direct_transport_imports(self):
        root=Path(__file__).resolve().parents[1]/'airreps'
        forbidden={'bleak','socket','IOBluetooth','serial','subprocess','ctypes','requests','urllib'}
        for name in ('virtual_update','virtual_journal','virtual_recovery','modern_control','modern_response'):
            tree=ast.parse((root/(name+'.py')).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):
                    self.assertFalse(any(a.name.split('.')[0] in forbidden for a in node.names),name)
                elif isinstance(node,ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split('.')[0],forbidden,name)
