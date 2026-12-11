"""Compare two static APK inventories, not method behavior or compatibility."""
import argparse
import json
from pathlib import Path
import sys

from airreps.apk_inventory import inventory


def compare(before,after):
    a,b=inventory(before),inventory(after)
    ac={c for d in a['dex'] for c in d['relevant_defined_classes']}
    bc={c for d in b['dex'] for c in d['relevant_defined_classes']}
    an,bn=set(a['native_libraries']),set(b['native_libraries'])
    ad,bd={d['sha256'] for d in a['dex']},{d['sha256'] for d in b['dex']}
    return dict(scope='static_apk_inventory_comparison',
                before_sha256=a['apk_sha256'],after_sha256=b['apk_sha256'],
                same_apk_bytes=a['apk_sha256']==b['apk_sha256'],
                relevant_classes_added=sorted(bc-ac),relevant_classes_removed=sorted(ac-bc),
                relevant_classes_shared=sorted(ac&bc),
                native_library_names_added=sorted(bn-an),native_library_names_removed=sorted(an-bn),
                identical_dex_sha256=sorted(ad&bd),
                possible_protection_markers=dict(before=a['possible_protection_markers'],
                                                 after=b['possible_protection_markers']),
                class_absence_proves_functionality_absent=False,
                shared_class_names_prove_method_equivalence=False,
                native_library_names_prove_binary_equivalence=False,
                publisher_authenticity_verified=False,dynamically_loaded_code_inspected=False,
                flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('before',type=Path)
    p.add_argument('after',type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(compare(a.before,a.after),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0
