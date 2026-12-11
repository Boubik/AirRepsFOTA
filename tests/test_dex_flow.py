import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from airreps.dex_flow import inspect_code
from airreps.apk_callgraph import build
from airreps.apk_inventory import inventory
from tests.test_dex_methods import fixture


def flow(*units):
    return inspect_code(struct.pack('<'+'H'*len(units),*units))


class FlowTests(unittest.TestCase):
    def test_conditional_and_literal(self):
        r=flow(0x0013,0x1c04,0x0038,3,0x000e,0x000e)
        self.assertEqual(r['normal_flow_reachable_count'],4)
        self.assertEqual(r['literal_catalog_candidates'],[
            dict(offset=0,value=0x1c04,command_id='0x1c04',catalog_name='state',
                 command_use_verified=False)])
        self.assertIn(dict(source=2,target=5,kind='condition_taken'),r['normal_flow_edges'])
        self.assertIn(dict(source=2,target=4,kind='condition_fallthrough'),r['normal_flow_edges'])
        self.assertFalse(r['exception_edges_included'])

    def test_goto_unreached_code(self):
        r=flow(0x0328,0x0013,0x1c04,0x000e)
        self.assertEqual(r['reachable_offsets'],[0,3])
        self.assertEqual(r['normal_flow_unreached_count'],1)
        self.assertEqual(len(r['literal_catalog_candidates']),1)

    def test_packed_switch_and_payload(self):
        # switch at 0, default return at 3, case return at 4, padding at 5.
        r=flow(0x002b,6,0,0x000e,0x000e,0,0x0100,1,7,0,4,0)
        self.assertEqual(r['switches'],[dict(offset=0,payload_offset=6,cases=1)])
        self.assertIn(dict(source=0,target=4,kind='switch_case',key=7),r['normal_flow_edges'])
        self.assertEqual(r['reachable_offsets'],[0,3,4])

    def test_sparse_switch_signed_keys(self):
        r=flow(0x002c,6,0,0x000e,0x000e,0,0x0200,2,0xffff,0xffff,2,0,4,0,3,0)
        self.assertEqual([e['key'] for e in r['normal_flow_edges'] if e['kind']=='switch_case'],[-1,2])

    def test_array_payload_not_code(self):
        r=flow(0x0026,4,0,0x000e,0x0300,2,2,0,0x1c04,0x0071)
        self.assertEqual(r['instruction_count'],2)
        self.assertEqual(r['literal_catalog_candidates'],[])

    def test_invalid_targets_and_fallthrough(self):
        for units in ((0x0128,0x0013,0x1c04,0x000e), # valid branch to 1, excluded below
                      (0x0228,0x0013,0x1c04,0x000e),
                      (0x7f28,),
                      (0x002b,4,0,0x000e),
                      (0x0013,0x1c04),
                      (0x0026,4,0,0x000e,0x0100,0,0,0)):
            if units[0]==0x0128:
                continue
            with self.subTest(units=units),self.assertRaises(ValueError):
                flow(*units)

    def test_negative_branch(self):
        r=flow(0x0012,0xff28)
        self.assertEqual(r['reachable_offsets'],[0,1])
        self.assertIn(dict(source=1,target=0,kind='goto'),r['normal_flow_edges'])


class GraphTests(unittest.TestCase):
    def test_apk_graph_from_fixture(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'sample.apk'
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('AndroidManifest.xml',b'fixture')
                z.writestr('classes.dex',fixture())
            entry='Lcom/airoha/FotaMgr;->start()V'
            report=inventory(p,include_flow=True)
            g=build(report,entry)
            self.assertEqual(g['entry_symbolically_reachable'],[entry])
            self.assertEqual(g['external_reference_counts'],{'Lcom/airoha/Helper;->run()V':1})
            self.assertTrue(g['call_sites'][0]['normal_flow_reachable'])
            self.assertFalse(g['runtime_dispatch_verified'])
            self.assertFalse(g['flash_allowed'])
            with self.assertRaises(ValueError):
                build(report,'missing')

    def test_graph_ignores_unreached_internal_edge(self):
        def method(sig,calls,reachable):
            return dict(signature=sig,invoke_references=calls,dynamic_invoke_sites=0,
                        normal_flow=dict(reachable_offsets=reachable,literal_catalog_candidates=[]))
        report=dict(apk_sha256='0'*64,dex=[dict(methods=[
            method('a',[dict(target='b',opcode='0x71',code_unit_offset=1),
                        dict(target='c',opcode='0x71',code_unit_offset=4)],[1]),
            method('b',[dict(target='a',opcode='0x71',code_unit_offset=0)],[0]),
            method('c',[],[0])])])
        g=build(report,'a')
        self.assertEqual(g['entry_symbolically_reachable'],['a','b'])
        self.assertFalse(g['call_sites'][1]['normal_flow_reachable'])
        self.assertFalse(g['exception_edges_included'])
