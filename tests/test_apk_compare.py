from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from airreps.apk_compare import compare
from tests.test_apk_inventory import fixture


class ApkCompareTests(unittest.TestCase):
    def test_class_and_library_differences(self):
        with TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a.apk',Path(tmp)/'b.apk'
            for path,descriptor,library in ((a,b'Lcom/airoha/FotaMgr;','liba.so'),
                                            (b,b'Lcom/stub/StubApp;','libjiagu.so')):
                with zipfile.ZipFile(path,'w') as z:
                    z.writestr('AndroidManifest.xml',b'fixture')
                    z.writestr('classes.dex',fixture(descriptor))
                    z.writestr('lib/arm64-v8a/'+library,b'fixture')
            r=compare(a,b)
            self.assertEqual(r['relevant_classes_removed'],['Lcom/airoha/FotaMgr;'])
            self.assertEqual(r['relevant_classes_added'],['Lcom/stub/StubApp;'])
            self.assertTrue(r['possible_protection_markers']['after'])
            self.assertFalse(r['class_absence_proves_functionality_absent'])
            self.assertFalse(r['flash_allowed'])
            same=compare(a,a)
            self.assertTrue(same['same_apk_bytes'])
            self.assertEqual(len(same['identical_dex_sha256']),1)
            self.assertFalse(same['shared_class_names_prove_method_equivalence'])
