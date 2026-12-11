"""Static DEX method definitions and symbolic invoke references.

Based on the AOSP DEX and Dalvik bytecode formats. This is a bounded
instruction walker, not a verifier, decompiler, or runtime call graph.
"""
import hashlib
from functools import lru_cache
import struct

from airreps.airreps_fota import require
from airreps.apk_inventory import dex_classes, MARKERS

MAX_METHODS=20000
MAX_UNITS=2000000
MAX_REFERENCES=100000
MAX_SIGNATURE_CHARS=16384
MAX_REPORT_CHARS=32*1024*1024

# Instruction lengths in 16-bit code units, standard DEX 035–040 only.
WIDTH={}
for width,ops in (
    (1,[0x00,0x01,0x04,0x07,*range(0x0a,0x13),0x1d,0x1e,0x21,0x27,0x28,
        *range(0x7b,0x90),*range(0xb0,0xd0)]),
    (2,[0x02,0x05,0x08,0x13,0x15,0x16,0x19,0x1a,0x1c,0x1f,0x20,0x22,0x23,0x29,
        *range(0x2d,0x3e),*range(0x44,0x6e),*range(0x90,0xb0),*range(0xd0,0xe3),0xfe,0xff]),
    (3,[0x03,0x06,0x09,0x14,0x17,0x1b,0x24,0x25,0x26,0x2a,0x2b,0x2c,
        *range(0x6e,0x73),*range(0x74,0x79),0xfc,0xfd]),
    (4,[0xfa,0xfb]),(5,[0x18])):
    WIDTH.update({op:width for op in ops})
INVOKE=set(range(0x6e,0x73))|set(range(0x74,0x79))|{0xfa,0xfb}


def walk(code):
    """Yield actual instruction boundaries; skip bounded embedded data payloads."""
    require(len(code)%2==0,'Odd instruction byte length')
    n=len(code)//2
    require(n<=MAX_UNITS,'Instruction limit exceeded')
    def unit(i):
        require(0<=i<n,'Truncated Dalvik instruction')
        return struct.unpack_from('<H',code,2*i)[0]
    i=0
    while i<n:
        first=unit(i)
        op=first&255
        if op==0 and first!=0:
            require(i%2==0,'Unaligned Dalvik payload')
            size=unit(i+1)
            if first==0x0100:
                width=4+2*size
            elif first==0x0200:
                width=2+4*size
            elif first==0x0300:
                require(size in (1,2,4,8),'Invalid array element width')
                count=unit(i+2)|(unit(i+3)<<16)
                width=4+(size*count+1)//2
            else:
                raise ValueError('Unknown Dalvik payload')
            require(i+width<=n,'Truncated Dalvik payload')
        else:
            require(op in WIDTH,'Unsupported Dalvik opcode')
            width=WIDTH[op]
            require(i+width<=n,'Truncated Dalvik instruction')
            yield i,op,unit(i+1) if op in INVOKE else None
        i+=width


def methods(data, *, include_flow=False, class_prefix=None, known_legacy=False):
    dex_classes(data,known_legacy=known_legacy)
    def table(offset,width):
        count,start=struct.unpack_from('<II',data,offset)
        require(count<=1000000 and ((count==0 and start==0) or
                (count>0 and start>=112 and start%4==0 and start+count*width<=len(data))),
                'Invalid DEX method table bounds')
        return count,start
    ns,so=table(56,4)
    nt,to=table(64,4)
    np,po=table(72,12)
    nf,fo=table(80,8)
    nm,mo=table(88,8)
    nc,co=table(96,32)
    def uleb(pos):
        value=0
        for shift in range(0,35,7):
            require(112<=pos<len(data),'Truncated ULEB128')
            b=data[pos]
            pos+=1
            require(shift!=28 or b<=15,'ULEB128 overflow')
            value|=(b&127)<<shift
            if b<128:
                return value,pos
        raise ValueError('Invalid ULEB128')
    @lru_cache(maxsize=4096)
    def string(i):
        require(i<ns,'Invalid string index')
        p=struct.unpack_from('<I',data,so+4*i)[0]
        _,p=uleb(p)
        end=data.find(b'\0',p,min(p+4096,len(data)))
        require(end!=-1,'Missing or oversized DEX string')
        # Preserve non-ASCII bytes losslessly for comparison, not Unicode decoding.
        return data[p:end].decode('ascii','backslashreplace')
    @lru_cache(maxsize=4096)
    def typ(i):
        require(i<nt,'Invalid type index')
        return string(struct.unpack_from('<I',data,to+4*i)[0])
    @lru_cache(maxsize=4096)
    def signature(i):
        require(i<nm,'Invalid method index')
        cls,proto,name=struct.unpack_from('<HHI',data,mo+8*i)
        require(proto<np,'Invalid prototype index')
        _,ret,params=struct.unpack_from('<III',data,po+12*proto)
        args=[]
        if params:
            require(params>=112 and params%4==0 and params+4<=len(data),'Invalid type list')
            count=struct.unpack_from('<I',data,params)[0]
            require(count<=1024 and params+4+2*count<=len(data),'Invalid type list bounds')
            args=[typ(struct.unpack_from('<H',data,params+4+2*j)[0]) for j in range(count)]
        sig=typ(cls)+'->'+string(name)+'('+''.join(args)+')'+typ(ret)
        require(len(sig)<=MAX_SIGNATURE_CHARS,'Method signature exceeds analysis limit')
        return sig
    result=[]
    seen=set()
    total_units=0
    total_references=0
    report_chars=0
    flow_edges=0
    flow_literals=0
    for c in range(nc):
        cls,_,_,_,_,_,pos,_=struct.unpack_from('<8I',data,co+32*c)
        name=typ(cls)
        selected=name.startswith(class_prefix) if class_prefix is not None else any(marker in name.lower() for marker in MARKERS)
        if not pos or not selected:
            continue
        counts=[]
        for _ in range(4):
            count,pos=uleb(pos)
            counts.append(count)
        require(sum(counts[:2])<=nf and sum(counts[2:])<=nm,'Invalid class data counts')
        for count in counts[:2]:
            idx=0
            for j in range(count):
                delta,pos=uleb(pos)
                _,pos=uleb(pos)
                idx+=delta
                require(idx<nf and (j==0 or delta>0),'Invalid encoded field index')
        for count in counts[2:]:
            idx=0
            for j in range(count):
                delta,pos=uleb(pos)
                access,pos=uleb(pos)
                code_off,pos=uleb(pos)
                idx+=delta
                require(idx<nm and (j==0 or delta>0) and idx not in seen and
                        struct.unpack_from('<H',data,mo+8*idx)[0]==cls,
                        'Invalid encoded method index or owner')
                seen.add(idx)
                require(len(result)<MAX_METHODS,'Selected method limit exceeded')
                sig=signature(idx)
                report_chars+=len(sig)
                require(report_chars<=MAX_REPORT_CHARS,'Method report size limit exceeded')
                item=dict(signature=sig,access_flags=access,code_present=bool(code_off),
                          instruction_sha256=None,code_units=0,invoke_references=[],
                          dynamic_invoke_sites=0)
                if code_off:
                    require(code_off>=112 and code_off%4==0 and code_off+16<=len(data),'Invalid code offset')
                    n=struct.unpack_from('<I',data,code_off+12)[0]
                    require(n>0 and code_off+16+2*n<=len(data),'Invalid instruction bounds')
                    total_units+=n
                    require(total_units<=MAX_UNITS,'Selected instruction budget exceeded')
                    code=data[code_off+16:code_off+16+2*n]
                    item.update(instruction_sha256=hashlib.sha256(code).hexdigest(),code_units=n)
                    for offset,op,target in walk(code):
                        if target is not None:
                            total_references+=1
                            require(total_references<=MAX_REFERENCES,'Invoke reference limit exceeded')
                            target_sig=signature(target)
                            report_chars+=len(target_sig)
                            require(report_chars<=MAX_REPORT_CHARS,'Method report size limit exceeded')
                            item['invoke_references'].append(dict(code_unit_offset=offset,
                                opcode=f'0x{op:02x}',target=target_sig))
                        elif op in (0xfc,0xfd):
                            item['dynamic_invoke_sites']+=1
                    if include_flow:
                        from airreps.dex_flow import inspect_code
                        flow=inspect_code(code)
                        flow_edges+=len(flow['normal_flow_edges'])
                        flow_literals+=len(flow['literal_catalog_candidates'])
                        require(flow_edges<=200000 and flow_literals<=20000,
                                'DEX flow report budget exceeded')
                        item['normal_flow']=flow
                result.append(item)
    return dict(methods=sorted(result,key=lambda r:r['signature']),
                selected_code_units=total_units,method_behavior_verified=False,
                runtime_call_graph_verified=False)
