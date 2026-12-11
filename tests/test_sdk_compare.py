import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from airreps.apk_inventory import dex_classes
from airreps.dex_methods import methods
from airreps.sdk_compare import OLD,NEW,collect,compare_profiles
from tests.test_dex_methods import fixture
from tests.test_apk_inventory import seal_dex


def profile(prefix,entries):
    return dict(namespace=prefix,apk_sha256='0'*64,
                known_legacy_sha1_exception=prefix==OLD,
                methods=[dict(signature=prefix+'Airoha1562FotaMgr;->'+name,
                              invoke_references=[dict(target=t) for t in calls])
                         for name,calls in entries])


class SDKComparisonTests(unittest.TestCase):
    def test_namespace_normalization_preserves_order(self):
        a=profile(OLD,[('configAgentReady()V',[OLD+'Stage;->run()V']),
                       ('startTwsCommit()V',['La;->x()V','Lb;->y()V'])])
        b=profile(NEW,[('configAgentReady()V',[NEW+'Stage;->run()V']),
                       ('startTwsCommit()V',['Lb;->y()V','La;->x()V'])])
        r=compare_profiles(a,b)
        self.assertEqual(r['shared_signatures'],2)
        self.assertEqual(r['matching_symbolic_call_lists'],1)
        self.assertFalse(r['key_methods']['startTwsCommit()V']['symbolic_calls_match'])
        self.assertFalse(r['call_list_is_runtime_order'])
        self.assertFalse(r['flash_allowed'])

    def test_missing_and_duplicate_methods(self):
        a=profile(OLD,[('startTwsCommit()V',[])])
        b=profile(NEW,[('configAgentReady()V',[])])
        r=compare_profiles(a,b)
        self.assertEqual(len(r['added_signatures']),1)
        self.assertEqual(len(r['removed_signatures']),1)
        self.assertIsNone(r['key_methods']['startTwsCommit()V']['symbolic_calls_match'])
        with self.assertRaises(ValueError):
            compare_profiles(a,profile(NEW,[('x()V',[]),('x()V',[])]))

    def test_exact_namespace_selection(self):
        self.assertEqual(len(methods(fixture(),class_prefix='Lcom/airoha/')['methods']),1)
        self.assertEqual(methods(fixture(),class_prefix=NEW)['methods'],[])

    def test_unpinned_bad_checksum_rejected_even_with_opt_in(self):
        data=bytearray(fixture())
        data[12]^=1
        import struct,zlib
        struct.pack_into('<I',data,8,zlib.adler32(data[12:])&0xffffffff)
        for opt in (False,True):
            with self.assertRaisesRegex(ValueError,'checksum'):
                dex_classes(bytes(data),known_legacy=opt)

    def test_legacy_apk_digest_required(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'other.apk'
            p.write_bytes(b'not legacy')
            with self.assertRaisesRegex(ValueError,'pinned research copy'):
                collect(p,legacy=True)
