"""Bounded static APK/DEX inventory. Never install, execute or extract an APK.

The result lists relevant defined class descriptors, not decompiled methods
or proof of functionality. Protected/dynamically loaded code may be absent.
APK signing and publisher authenticity are not verified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zipfile
import zlib

from airreps.airreps_fota import require

MAX_APK=128*1024*1024
MAX_DEX=64*1024*1024
MAX_TOTAL_DEX=128*1024*1024
MAX_MEMBERS=20000
DEX_NAME=re.compile(r'classes(?:[2-9]|[1-9][0-9]+)?\.dex')
MARKERS=('fota','race','airoha','jiagu','stubapp')


LEGACY_DEX_SHA256='7d5a2f73b41dbd744626d6f0046a8733e77d4c94dec65b1887f60075d3137f6e'


def dex_classes(data, *, known_legacy=False):
    require(112<=len(data)<=MAX_DEX and data[:4]==b'dex\n' and
            data[4:7] in (b'035',b'037',b'038',b'039',b'040') and data[7]==0,
            'Unsupported DEX format')
    require(struct.unpack_from('<III',data,32)==(len(data),112,0x12345678),
            'Invalid DEX header')
    sha1_ok=data[12:32]==hashlib.sha1(data[32:]).digest()
    adler_ok=struct.unpack_from('<I',data,8)[0]==zlib.adler32(data[12:])&0xffffffff
    pinned_exception=(known_legacy and hashlib.sha256(data).hexdigest()==LEGACY_DEX_SHA256)
    require(adler_ok and (sha1_ok or pinned_exception),'DEX checksum mismatch')
    ns,so,nt,to=struct.unpack_from('<IIII',data,56)
    nc,co=struct.unpack_from('<II',data,96)
    for count,off,width in ((ns,so,4),(nt,to,4),(nc,co,32)):
        require(count<=1000000 and ((count==0 and off==0) or
                (count>0 and off>=112 and off%4==0 and off+count*width<=len(data))),
                'Invalid DEX table bounds')

    def descriptor(index):
        require(index<nt,'Invalid DEX type index')
        si=struct.unpack_from('<I',data,to+4*index)[0]
        require(si<ns,'Invalid DEX descriptor index')
        off=struct.unpack_from('<I',data,so+4*si)[0]
        require(112<=off<len(data),'Invalid DEX string offset')
        # Skip bounded ULEB128 UTF-16 length. Only ASCII class names are
        # relevant to these markers; other descriptors remain unclassified.
        for _ in range(5):
            require(off<len(data),'Truncated DEX string length')
            b=data[off]
            off+=1
            if not b&128:
                break
        else:
            raise ValueError('Invalid DEX string length')
        end=data.find(b'\0',off,min(len(data),off+4096))
        require(end!=-1,'Missing or oversized DEX descriptor')
        try:
            return data[off:end].decode('ascii')
        except UnicodeDecodeError:
            return None

    matched=[]
    seen=set()
    for i in range(nc):
        index=struct.unpack_from('<I',data,co+32*i)[0]
        require(index not in seen,'Duplicate DEX class definition')
        seen.add(index)
        name=descriptor(index)
        if name and any(marker in name.lower() for marker in MARKERS):
            matched.append(name)
    return dict(class_definitions=nc,relevant_defined_classes=sorted(matched))


def inventory(path, *, include_methods=False, include_flow=False):
    include_methods=include_methods or include_flow
    path=Path(path)
    require(path.is_file() and 0<path.stat().st_size<=MAX_APK,'Invalid APK size')
    # Read the bounded input once so its reported digest binds the ZIP bytes.
    with path.open('rb') as f:
        raw=f.read(MAX_APK+1)
    require(0<len(raw)<=MAX_APK,'Invalid APK size')
    import io
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=z.infolist()
        require(len(members)<=MAX_MEMBERS and len({x.filename for x in members})==len(members),
                'Unexpected APK member count or duplicates')
        require('AndroidManifest.xml' in z.namelist(),'Missing Android manifest')
        dex=[x for x in members if DEX_NAME.fullmatch(x.filename)]
        require(dex and sum(x.file_size for x in dex)<=MAX_TOTAL_DEX,'Missing or oversized DEX inventory')
        report=[]
        for item in sorted(dex,key=lambda x:x.filename):
            require(0<item.file_size<=MAX_DEX,'Invalid DEX size')
            data=z.read(item)
            require(len(data)==item.file_size,'DEX size mismatch')
            entry=dict(member=item.filename,sha256=hashlib.sha256(data).hexdigest(),
                       bytes=len(data),**dex_classes(data))
            if include_methods:
                from airreps.dex_methods import methods
                entry.update(methods(data,include_flow=include_flow))
            report.append(entry)
        native=sorted(x.filename for x in members if x.filename.startswith('lib/') and x.filename.endswith('.so'))
    return dict(scope='static_apk_inventory',apk_sha256=hashlib.sha256(raw).hexdigest(),
                apk_bytes=len(raw),dex=report,native_libraries=native,
                possible_protection_markers=any('jiagu' in n.lower() for n in native)
                or any('jiagu' in c.lower() or 'stubapp' in c.lower()
                       for d in report for c in d['relevant_defined_classes']),
                publisher_authenticity_verified=False,method_behavior_verified=False,
                dynamically_loaded_code_inspected=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    p.add_argument('--methods',action='store_true',help='Include selected defined methods and symbolic invoke references')
    p.add_argument('--flow',action='store_true',help='Include normal-flow edges and candidate literals (implies --methods)')
    a=p.parse_args()
    try:
        print(json.dumps(inventory(a.apk,include_methods=a.methods,include_flow=a.flow),indent=2))
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,struct.error) as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0
