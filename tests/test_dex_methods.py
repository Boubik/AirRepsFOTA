import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from airreps.dex_methods import methods, walk
from airreps.apk_inventory import inventory
from airreps.apk_compare import compare
from tests.test_apk_inventory import seal_dex


def fixture(code=(0x0071,1,0,0x000e)):
    # Minimal synthetic DEX table fixture: FotaMgr.start() calls Helper.run().
    strings=(b'Lcom/airoha/FotaMgr;',b'Lcom/airoha/Helper;',b'V',b'start',b'run')
    data=bytearray(204)
    data[:8]=b'dex\n035\0'
    struct.pack_into('<IIIIIIIIIIII',data,56,5,112,3,132,1,144,0,0,2,156,1,172)
    for i in range(3):
        struct.pack_into('<I',data,132+i*4,i)
    struct.pack_into('<III',data,144,2,2,0)
    struct.pack_into('<HHIHHI',data,156,0,0,3,1,0,4)
    for i,s in enumerate(strings):
        struct.pack_into('<I',data,112+4*i,len(data))
        data.extend(bytes((len(s),))+s+b'\0')
    # code_off follows class_data; use a two-byte ULEB value.
    pos=len(data)
    offset=(pos+8+3)&~3
    data.extend(bytes((0,0,1,0,0,9,(offset&127)|128,offset>>7)))
    data.extend(b'\0'*(offset-len(data)))
    struct.pack_into('<I',data,172+24,pos)
    data.extend(struct.pack('<HHHHII',1,0,0,0,0,len(code)))
    data.extend(struct.pack('<'+'H'*len(code),*code))
    struct.pack_into('<III',data,32,len(data),112,0x12345678)
    return seal_dex(data)


class MethodInventoryTests(unittest.TestCase):
    def test_symbolic_method_reference(self):
        r=methods(fixture())
        self.assertEqual(r['selected_code_units'],4)
        self.assertEqual(len(r['methods']),1)
        m=r['methods'][0]
        self.assertEqual(m['signature'],'Lcom/airoha/FotaMgr;->start()V')
        self.assertEqual(m['invoke_references'],[
            dict(code_unit_offset=0,opcode='0x71',target='Lcom/airoha/Helper;->run()V')])
        self.assertFalse(r['runtime_call_graph_verified'])

    def test_operand_is_not_an_opcode(self):
        # const/16 operand has low byte 0x71; no invoke at that offset.
        r=methods(fixture((0x0013,0x0071,0x000e)))
        self.assertEqual(r['methods'][0]['invoke_references'],[])

    def test_payload_is_not_executable_instruction(self):
        units=(0x0300,2,2,0,0x0071,0x0072,0x000e)
        code=struct.pack('<7H',*units)
        self.assertEqual(list(walk(code)),[(6,0x0e,None)])

    def test_unsupported_or_truncated_instruction(self):
        for code in ((0x0073,),(0x0071,1),(0x0300,2,100,0),(0x0071,99,0)):
            with self.assertRaises(ValueError):
                methods(fixture(code))

    def test_custom_invocation_not_resolved(self):
        m=methods(fixture((0x00fc,0,0,0x000e)))['methods'][0]
        self.assertEqual(m['dynamic_invoke_sites'],1)
        self.assertEqual(m['invoke_references'],[])

    def test_apk_opt_in_and_method_diff(self):
        with TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'old.apk',Path(tmp)/'new.apk'
            for path,data in ((a,fixture()),(b,fixture((0x000e,)))):
                with zipfile.ZipFile(path,'w') as z:
                    z.writestr('AndroidManifest.xml',b'fixture')
                    z.writestr('classes.dex',data)
            self.assertNotIn('methods',inventory(a)['dex'][0])
            self.assertEqual(len(inventory(a,include_methods=True)['dex'][0]['methods']),1)
            diff=compare(a,b,include_methods=True)['method_comparison']
            self.assertEqual(len(diff['changed']),1)
            self.assertIn('instruction_sha256',diff['changed'][0]['changed_fields'])
            self.assertIn('invoke_references',diff['changed'][0]['changed_fields'])
            self.assertFalse(diff['method_equivalence_verified'])
