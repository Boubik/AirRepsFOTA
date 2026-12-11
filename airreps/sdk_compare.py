"""Offline comparison of explicitly selected Airoha 1562 SDK namespaces.

The older exact APK has a known DEX SHA-1 discrepancy. Only its pinned
APK AND DEX SHA-256 can enter the special research path. This is not
publisher authentication or a general invalid-DEX acceptance mode.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

from airreps.airreps_fota import require
from airreps.apk_inventory import MAX_APK,MAX_DEX,MAX_TOTAL_DEX,MAX_MEMBERS,DEX_NAME,LEGACY_DEX_SHA256
from airreps.dex_methods import methods

LEGACY_APK_SHA256='33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b'
OLD='Lcom/airoha/libfota/'
NEW='Lcom/airoha/libfota1562/'
KEY_METHODS=(
    'configAgentReady()V','configPartnerReady()V',
    'configUpdateAgentFotaPartitionStages(Z)V','configUpdatePartnerFotaPartitionStages()V',
    'startUpdateDualFotaPartition(Ljava/lang/String;Ljava/lang/String;)V',
    'startUpdateDualFileSystemPartition(Ljava/lang/String;Z)V',
    'startSingleCommit()V','startTwsCommit()V',
    'handleTwsQueriedStates()V','handleQueriedStates(I)V',
    'setAgentFotaState([B)V','setClientFotaState([B)V',
)


def collect(path,*,legacy=False):
    with Path(path).open('rb') as f:
        raw=f.read(MAX_APK+1)
    require(0<len(raw)<=MAX_APK,'Invalid APK size')
    digest=hashlib.sha256(raw).hexdigest()
    if legacy:
        require(digest==LEGACY_APK_SHA256,'Legacy APK does not match pinned research copy')
    prefix=OLD if legacy else NEW
    result=[]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=z.infolist()
        names={x.filename for x in members}
        require(len(names)==len(members)<=MAX_MEMBERS and 'AndroidManifest.xml' in names,
                'Invalid APK container')
        dex=[x for x in members if DEX_NAME.fullmatch(x.filename)]
        require(dex and sum(x.file_size for x in dex)<=MAX_TOTAL_DEX,'Invalid DEX inventory')
        if legacy:
            require(len(dex)==1 and dex[0].filename=='classes.dex','Unexpected legacy DEX inventory')
        for item in dex:
            require(112<=item.file_size<=MAX_DEX,'Invalid DEX size')
            data=z.read(item)
            require(len(data)==item.file_size,'DEX size mismatch')
            if legacy:
                require(hashlib.sha256(data).hexdigest()==LEGACY_DEX_SHA256,'Unexpected legacy DEX digest')
            result.extend(methods(data,class_prefix=prefix,known_legacy=legacy)['methods'])
            require(len(result)<=20000,'SDK method budget exceeded')
    require(result,'Selected SDK namespace absent')
    return dict(apk_sha256=digest,namespace=prefix,methods=result,
                known_legacy_sha1_exception=legacy,publisher_authenticity_verified=False)


def compare_profiles(before,after):
    def index(report,prefix):
        require(report['namespace']==prefix,'Wrong SDK namespace')
        result={}
        for m in report['methods']:
            require(m['signature'].startswith(prefix),'Unexpected method owner namespace')
            sig=m['signature'].replace(prefix,OLD)
            require(sig not in result,'Duplicate normalized signature')
            result[sig]=[x['target'].replace(prefix,OLD) for x in m['invoke_references']]
        return result
    a,b=index(before,OLD),index(after,NEW)
    common=a.keys()&b.keys()
    same=sorted(k for k in common if a[k]==b[k])
    changed=sorted(common-set(same))
    focus={}
    for name in KEY_METHODS:
        sig=OLD+'Airoha1562FotaMgr;->'+name
        x,y=a.get(sig),b.get(sig)
        focus[name]=dict(before_present=x is not None,after_present=y is not None,
                         symbolic_calls_match=x==y if x is not None and y is not None else None,
                         before_calls=x,after_calls=y)
    return dict(scope='static_1562_sdk_namespace_comparison',
                before_apk_sha256=before['apk_sha256'],after_apk_sha256=after['apk_sha256'],
                before_methods=len(a),after_methods=len(b),
                shared_signatures=len(common),matching_symbolic_call_lists=len(same),
                changed_symbolic_call_lists=len(changed),added_signatures=sorted(b.keys()-a.keys()),
                removed_signatures=sorted(a.keys()-b.keys()),changed_signatures=changed,
                key_methods=focus,legacy_sha1_exception=before['known_legacy_sha1_exception'],
                call_list_is_runtime_order=False,semantic_equivalence_verified=False,
                modern_s505_applicability_verified=False,recovery_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('legacy',type=Path)
    p.add_argument('candidate',type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(compare_profiles(collect(a.legacy,legacy=True),collect(a.candidate)),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
