"""Symbolic call-site graph for selected APK method definitions.

An edge means an invoke operand references a signature, not that the call
executes or resolves to that implementation at runtime.
"""
import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.apk_inventory import inventory


def build(report,entry=None):
    selected={}
    for dex in report['dex']:
        for method in dex['methods']:
            sig=method['signature']
            require(sig not in selected,'Duplicate selected method signature')
            require(len(selected)<20000,'APK graph method limit exceeded')
            selected[sig]=method
    require(entry is None or entry in selected,'Entry signature not in selected definitions')
    edges=[]
    adjacency=defaultdict(set)
    external=Counter()
    literal_candidates=Counter()
    dynamic=0
    for sig,m in sorted(selected.items()):
        dynamic+=m['dynamic_invoke_sites']
        flow=m.get('normal_flow')
        reachable=set(flow['reachable_offsets']) if flow is not None else None
        if flow:
            for item in flow['literal_catalog_candidates']:
                literal_candidates[item['command_id']]+=1
        for call in m['invoke_references']:
            require(len(edges)<100000,'APK graph edge limit exceeded')
            target=call['target']
            internal=target in selected
            normal_reachable=call['code_unit_offset'] in reachable if reachable is not None else None
            edges.append(dict(source=sig,target=target,offset=call['code_unit_offset'],
                              opcode=call['opcode'],target_in_selected_definitions=internal,
                              normal_flow_reachable=normal_reachable))
            if internal and normal_reachable is not False:
                adjacency[sig].add(target)
            elif not internal:
                external[target]+=1
    reached=None
    if entry is not None:
        reached=set()
        todo=deque([entry])
        while todo:
            sig=todo.popleft()
            if sig in reached:
                continue
            reached.add(sig)
            todo.extend(sorted(adjacency[sig]-reached))
    return dict(scope='static_symbolic_invoke_graph',apk_sha256=report['apk_sha256'],
                selected_method_count=len(selected),call_sites=edges,
                external_reference_counts=dict(sorted(external.items())),
                unresolved_custom_invoke_sites=dynamic,
                candidate_literal_counts=dict(sorted(literal_candidates.items())),
                entry=entry,entry_symbolically_reachable=sorted(reached) if reached is not None else None,
                normal_flow_only=True,exception_edges_included=False,
                runtime_dispatch_verified=False,race_command_use_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    p.add_argument('--entry',help='Exact selected method signature for symbolic reachability')
    a=p.parse_args()
    try:
        print(json.dumps(build(inventory(a.apk,include_methods=True,include_flow=True),a.entry),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    return 0
