"""Survey protected APK containers without unpacking or executing loaders.

Unlike apk-inventory, this reports DEX header claims and checksum failures
without interpreting invalid DEX as verified executable bytecode.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import sys
import zipfile
import zlib

from airreps.airreps_fota import require
from airreps.apk_inventory import MAX_APK,MAX_DEX,MAX_TOTAL_DEX,MAX_MEMBERS,DEX_NAME

MAX_RESOURCE=32*1024*1024
KEYWORDS=re.compile(r'firmware|\bfota\b|\bota\b|file system|upgrad',re.I)


def dex_metadata(data):
    require(112<=len(data)<=MAX_DEX and data[:4]==b'dex\n','Missing standard DEX header')
    file_size,header_size,endian=struct.unpack_from('<III',data,32)
    require(header_size==112 and endian==0x12345678,'Unsupported DEX header')
    size,offset=struct.unpack_from('<II',data,104)
    end=offset+size
    require(112<=end<=len(data),'Invalid declared data bounds')
    classes,start=struct.unpack_from('<II',data,96)
    require(classes<=1000000 and ((classes==0 and start==0) or
            (classes>0 and start>=112 and start+32*classes<=end)),'Invalid declared class table')
    return dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),
                declared_file_size=file_size,declared_class_count=classes,
                declared_data_end=end,bytes_after_declared_data=len(data)-end,
                sha1_matches=data[12:32]==hashlib.sha1(data[32:]).digest(),
                adler32_matches=struct.unpack_from('<I',data,8)[0]==zlib.adler32(data[12:])&0xffffffff,
                header_claims_only=True,executable_code_verified=False)


def resource_hints(data):
    """Read the global resource string pool, not UI execution or layout mapping."""
    require(12<=len(data)<=MAX_RESOURCE,'Invalid resource table size')
    typ,head,total=struct.unpack_from('<HHI',data)
    require(typ==2 and 12<=head<=total==len(data),'Invalid resource table')
    p=head
    require(p+28<=total,'Missing global resource string pool')
    kind,h,n,count,styles,flags,start,style=struct.unpack_from('<HH6I',data,p)
    require(kind==1 and 28<=h<=n and p+n<=total and count<=100000
            and h+4*(count+styles)<=start<=n and (style==0 or start<=style<=n),
            'Invalid resource string pool')
    stop=p+(style or n)
    def length(i,width):
        require(i+width<=stop,'Truncated resource string length')
        value=int.from_bytes(data[i:i+width],'little')
        high=1<<(8*width-1)
        i+=width
        if value&high:
            require(i+width<=stop,'Truncated extended resource string length')
            value=((value&(high-1))<<(8*width))|int.from_bytes(data[i:i+width],'little')
            i+=width
        return value,i
    matches=set()
    utf8=bool(flags&256)
    budget=0
    for index in range(count):
        i=p+start+struct.unpack_from('<I',data,p+h+4*index)[0]
        require(p+start<=i<stop,'Invalid resource string offset')
        units,i=length(i,1 if utf8 else 2)
        if utf8:
            units,i=length(i,1)
        width=1 if utf8 else 2
        end=i+units*width
        require(end+width<=stop and data[end:end+width]==b'\0'*width,'Invalid resource string bounds')
        budget+=end-i
        require(budget<=64*1024*1024,'Resource string inspection budget exceeded')
        if end-i>4096:
            continue
        text=data[i:end].decode('utf-8' if utf8 else 'utf-16le','replace')
        if KEYWORDS.search(text) and re.search(r'[a-zA-Z]{4}',text):
            matches.add(text)
            require(len(matches)<=1000,'Resource hint count exceeds limit')
    return sorted(matches)


def survey(path):
    with Path(path).open('rb') as f:
        raw=f.read(MAX_APK+1)
    require(0<len(raw)<=MAX_APK,'Invalid APK size')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=z.infolist()
        names={x.filename for x in members}
        require(len(members)<=MAX_MEMBERS and len(names)==len(members)
                and 'AndroidManifest.xml' in names,'Invalid APK container')
        dex=[x for x in members if DEX_NAME.fullmatch(x.filename)]
        require(dex and sum(x.file_size for x in dex)<=MAX_TOTAL_DEX,'Invalid DEX inventory')
        entries=[]
        for item in sorted(dex,key=lambda x:x.filename):
            require(112<=item.file_size<=MAX_DEX,'Invalid DEX size')
            entries.append(dict(member=item.filename,**dex_metadata(z.read(item))))
        markers=sorted(n for n in names if n.startswith(('assets/','lib/'))
                       and ('jiagu' in n.lower() or n=='assets/.jgapp'))
        hints=[]
        if 'resources.arsc' in names:
            require(z.getinfo('resources.arsc').file_size<=MAX_RESOURCE,'Oversized resource table')
            hints=resource_hints(z.read('resources.arsc'))
    return dict(scope='apk_container_and_ui_resource_survey',
                apk_sha256=hashlib.sha256(raw).hexdigest(),dex=entries,
                protection_marker_paths=markers,resource_text_hints=hints,
                resource_text_is_protocol_evidence=False,protected_code_inspected=False,
                publisher_authenticity_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(survey(a.apk),indent=2,ensure_ascii=False))
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,struct.error) as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0
