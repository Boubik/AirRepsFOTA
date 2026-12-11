"""Static normal-flow branch and literal inventory, not a DEX verifier."""
import struct
from airreps.airreps_fota import require
from airreps.dex_methods import walk, WIDTH
from airreps.race_catalog import describe

MAX_EDGES=100000
MAX_INSTRUCTIONS=100000
MAX_LITERALS=10000


def signed(n,bits):
    return n-(1<<bits) if n&(1<<(bits-1)) else n


def inspect_code(code):
    instructions={}
    for i,op,_ in walk(code):
        require(len(instructions)<MAX_INSTRUCTIONS,'Flow instruction limit exceeded')
        instructions[i]=op
    n=len(code)//2
    def u(i):
        require(0<=i<n,'Code operand outside method')
        return struct.unpack_from('<H',code,i*2)[0]
    def s32(i):
        return signed(u(i)|(u(i+1)<<16),32)
    edges=[]
    literals=[]
    switches=[]
    terminal=[]
    def edge(src,dst,kind,**extra):
        require(dst in instructions,'Branch or fallthrough is not an instruction boundary')
        require(len(edges)<MAX_EDGES,'Flow edge limit exceeded')
        edges.append(dict(source=src,target=dst,kind=kind,**extra))
    require(0 in instructions,'Missing method entry instruction')
    # Enumerate payload starts independently using already validated boundaries.
    payloads={}
    p=0
    while p<n:
        if p in instructions:
            p+=WIDTH[instructions[p]]
        else:
            ident=u(p)
            size=u(p+1)
            payloads[p]=ident
            if ident==0x0100:
                p+=4+2*size
            elif ident==0x0200:
                p+=2+4*size
            else:
                p+=4+(size*(u(p+2)|(u(p+3)<<16))+1)//2
    for i,op in instructions.items():
        following=i+WIDTH[op]
        if op in (0x0e,0x0f,0x10,0x11,0x27):
            terminal.append(i)
        elif op==0x28:
            edge(i,i+signed(u(i)>>8,8),'goto')
        elif op==0x29:
            edge(i,i+signed(u(i+1),16),'goto')
        elif op==0x2a:
            edge(i,i+s32(i+1),'goto')
        elif 0x32<=op<=0x3d:
            edge(i,i+signed(u(i+1),16),'condition_taken')
            edge(i,following,'condition_fallthrough')
        elif op in (0x2b,0x2c):
            p=i+s32(i+1)
            require(payloads.get(p)==(0x0100 if op==0x2b else 0x0200),
                    'Switch target is not matching payload boundary')
            size=u(p+1)
            keys=[s32(p+2)+j for j in range(size)] if op==0x2b else [s32(p+2+2*j) for j in range(size)]
            require(all(-2**31<=k<2**31 for k in keys) and
                    all(a<b for a,b in zip(keys,keys[1:])), 'Invalid switch keys')
            start=p+4 if op==0x2b else p+2+2*size
            for j,key in enumerate(keys):
                edge(i,i+s32(start+2*j),'switch_case',key=key)
            edge(i,following,'switch_default')
            switches.append(dict(offset=i,payload_offset=p,cases=size))
        else:
            if op==0x26:
                p=i+s32(i+1)
                require(payloads.get(p)==0x0300,'Array target is not matching payload boundary')
            # A NOP alignment unit immediately before data is not automatically
            # executable; record a gap rather than treating data as an edge.
            if following in instructions:
                edge(i,following,'fallthrough')
            elif following==n or following in payloads:
                terminal.append(i)
            else:
                raise ValueError('Invalid fallthrough')
        value=None
        if op==0x12:
            value=signed(u(i)>>12,4)
        elif op==0x13:
            value=signed(u(i+1),16)
        elif op==0x14:
            value=s32(i+1)
        elif op==0x15:
            value=signed(u(i+1),16)<<16
        if value is not None:
            cid=value if 0<=value<=0xffff else None
            profile=describe(cid) if cid is not None else None
            if profile and profile['family']!='unknown':
                require(len(literals)<MAX_LITERALS,'Literal candidate limit exceeded')
                literals.append(dict(offset=i,value=value,command_id=f'0x{cid:04x}',
                                     catalog_name=profile['name'],command_use_verified=False))
    adjacency={}
    for e in edges:
        adjacency.setdefault(e['source'],[]).append(e['target'])
    reachable=set()
    todo=[0]
    while todo:
        i=todo.pop()
        if i in reachable:
            continue
        reachable.add(i)
        todo.extend(adjacency.get(i,()))
    gaps=[i for i in terminal if instructions[i] not in (0x0e,0x0f,0x10,0x11,0x27)]
    require(not any(i in reachable for i in gaps),'Reachable fallthrough into payload or beyond method')
    return dict(instruction_count=len(instructions),normal_flow_edges=edges,
                normal_flow_reachable_count=len(reachable),
                normal_flow_unreached_count=len(instructions)-len(reachable),
                reachable_offsets=sorted(reachable),switches=switches,
                literal_catalog_candidates=literals,
                exception_edges_included=False,complete_control_flow_verified=False,
                race_command_use_verified=False)
