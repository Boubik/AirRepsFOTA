"""Compare a retained updater RACE capture to existing source-derived fixtures.

Strict single-outstanding correlation only. Pipelining, unknown profiles,
missing ACKs and detached/reset outcomes remain ambiguous. Capture provenance
and device effects are never inferred. No live transport or replay.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

from airreps.airreps_fota import require
from airreps.race_capture import Stream,header,MAX_INPUT,MAX_CHUNK,MAX_RECORDS,MAX_FRAMES
from airreps import modern_control as control,modern_response as response
from airreps.fota_codec import decode_page,padded_package,PAGE,BLANK
from airreps.workspace_status import START,LENGTH

CONTROL_IDS={v[0]:k for k,v in control.PROFILE_1562.items()}


def profile(raw):
    cid=header(raw,'tx')
    partner=cid==0x0d01
    if partner:
        require(raw[6:8]==b'\x05\x07','Unknown request relay destination')
        inner=raw[8:]
        cid=header(inner,'tx')
    else:
        inner=raw
    stage=CONTROL_IDS.get(cid)
    address=None
    page_digest=None
    if cid==0x0402:
        stage='program'
        address,data=decode_page(raw,partner=partner)
        page_digest=hashlib.sha256(data).hexdigest()
    elif cid==0x0404:
        stage='erase'
        require(len(inner)==17,'Unexpected erase request size')
        address=int.from_bytes(inner[9:13],'little')
        require(raw==response.erase_request(address,partner=partner),'Unknown erase request profile')
    elif stage is not None:
        control.decode(raw,stage,partner=partner)
    else:
        return None
    return dict(stage=stage,partner=partner,address=address,page_sha256=page_digest)


def analyze(records):
    streams={d:Stream(d) for d in ('tx','rx')}
    pending=None
    results=[]
    counts=Counter()
    frames=decoded=0
    unmatched=0
    unknown_tx=0
    # Unknown non-update commands are counted, but are not assigned success.
    # Any new TX while pending ends the previous correlation as ambiguous.
    def finish(outcome,index=None,detail=None,status=None):
        nonlocal pending
        p=pending
        if p['profile'] is not None:
            x=p['profile']
            results.append(dict(request_frame=p['index'],response_frame=index,
                          stage=x['stage'],route='relay' if x['partner'] else 'direct',
                          address=hex(x['address']) if x['address'] is not None else None,
                          outcome=outcome,status=status,detail=detail,
                          **({'page_sha256':x['page_sha256']} if x['stage']=='program' else {})))
            counts[(x['stage'],outcome)]+=1
        pending=None
    for i,entry in enumerate(records,1):
        require(i<=MAX_RECORDS and isinstance(entry,dict) and set(entry)=={'direction','hex'}
                and entry['direction'] in streams and isinstance(entry['hex'],str)
                and 0<len(entry['hex'])<=2*MAX_CHUNK and len(entry['hex'])%2==0
                and re.fullmatch('[0-9a-fA-F]+',entry['hex']) is not None,'Invalid capture record')
        d=entry['direction']
        chunk=bytes.fromhex(entry['hex'])
        decoded+=len(chunk)
        require(decoded<=MAX_INPUT,'Capture decoded limit')
        for raw in streams[d].feed(chunk):
            frames+=1
            require(frames<=MAX_FRAMES,'Capture frame limit')
            cid=header(raw,d)
            if d=='tx':
                overlap=pending is not None and (pending['profile'] is not None or not pending['received'])
                if pending is not None:
                    finish('overlapping_request')
                try:
                    p=profile(raw)
                except ValueError:
                    # Keep candidate family as evidence, not a supported request.
                    inner_id=int.from_bytes(raw[12:14],'little') if cid==0x0d01 and len(raw)>=14 else cid
                    stage=CONTROL_IDS.get(inner_id,{0x0402:'program',0x0404:'erase'}.get(inner_id))
                    if stage:
                        counts[(stage,'request_profile_mismatch')]+=1
                    p=None
                if p is None:
                    unknown_tx+=1
                pending=dict(index=frames,profile=p,replies=[],overlap=overlap,received=False)
                continue
            if pending is None:
                unmatched+=1
                continue
            p=pending['profile']
            if p is None:
                # Unknown exchange never supplies positive update evidence.
                pending['received']=True
                continue
            if pending['overlap']:
                finish('response_after_overlapping_request',frames)
                continue
            if p['stage']=='detach_reset':
                finish('reset_effect_unknown',frames)
                continue
            if p['partner'] and cid==0x0d01 and raw[1]==0x5b and len(raw)==7:
                if not pending['replies'] and raw==response.ACK:
                    pending['replies'].append(raw)
                    continue
                finish('relay_ack_rejected_or_duplicate',frames)
                continue
            try:
                r=response.inspect_reply(pending['replies']+[raw],p['stage'],
                                         partner=p['partner'],address=p['address'])
            except ValueError as exc:
                finish('response_profile_mismatch',frames,str(exc))
                continue
            finish('zero_status_fixture_match' if r['status']==0 else 'nonzero_status_review',
                   frames,r['sdk_status_class'],r['status'])
    require(frames>0,'Empty capture')
    if pending is not None:
        finish('reset_effect_unknown' if pending['profile'] and pending['profile']['stage']=='detach_reset'
               else 'missing_response')
    trailing={d:len(s.buffer) for d,s in streams.items()}
    return dict(scope='offline_updater_capture_fixture_comparison',
                frames=frames,trailing_fragment_bytes=trailing,
                all_frames_complete=not any(trailing.values()),
                unsupported_request_frames=unknown_tx,unmatched_response_frames=unmatched,
                counts=[dict(stage=s,outcome=o,count=n) for (s,o),n in sorted(counts.items())],
                exchanges=results,actual_capture_provenance_verified=False,
                pipelined_correlation_supported=False,device_effect_verified=False,
                actual_integrity_verified=False,activation_verified=False,
                automatic_retry_allowed=False,recovery_verified=False,flash_allowed=False)



def compare_candidate(report,packages,agent):
    """Compare retained request digests, not flash contents or write effects."""
    require(agent in ('left','right') and set(packages)=={'left','right'},'Explicit agent side and both packages required')
    result={}
    for side in ('left','right'):
        target=padded_package(packages[side])
        expected={START+i:hashlib.sha256(target[i:i+PAGE]).hexdigest()
                  for i in range(0,len(target),PAGE)}
        nonblank={START+i for i in range(0,len(target),PAGE) if target[i:i+PAGE]!=BLANK}
        route='direct' if side==agent else 'relay'
        matching=set()
        zero_reply=set()
        mismatches=[]
        attempts=Counter()
        blank_writes=0
        for x in report['exchanges']:
            if x['stage']!='program' or x['route']!=route:
                continue
            address=int(x['address'],16)
            attempts[address]+=1
            if address not in expected or x['page_sha256']!=expected[address]:
                mismatches.append(dict(request_frame=x['request_frame'],address=x['address'],
                                       reason='outside_padded_package' if address not in expected else 'payload_digest_mismatch'))
                continue
            matching.add(address)
            if address not in nonblank:
                blank_writes+=1
            if x['outcome']=='zero_status_fixture_match':
                zero_reply.add(address)
        result[side]=dict(route=route,expected_nonblank_pages=len(nonblank),
                          observed_program_requests=sum(attempts.values()),
                          distinct_requested_addresses=len(attempts),
                          matching_nonblank_pages=len(nonblank & matching),
                          matching_nonblank_pages_with_zero_fixture_reply=len(nonblank & zero_reply),
                          missing_nonblank_pages=len(nonblank-matching),
                          missing_nonblank_addresses=[hex(a) for a in sorted(nonblank-matching)],
                          duplicate_request_count=sum(n-1 for n in attempts.values()),
                          matching_blank_page_requests=blank_writes,
                          mismatches=mismatches,
                          all_nonblank_payloads_observed=nonblank<=matching and not mismatches,
                          all_nonblank_payloads_with_zero_fixture_reply=nonblank<=zero_reply and not mismatches,
                          device_contents_verified=False)
    return dict(scope='retained_program_request_payload_comparison',agent_side_assumed=agent,
                physical_route_mapping_verified=False,sides=result,
                package_sha256={s:hashlib.sha256(packages[s]).hexdigest() for s in packages},
                device_effect_verified=False,post_program_integrity_verified=False,
                activation_verified=False,resume_allowed=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture',type=Path,help='One connection, RACE JSONL chunks')
    p.add_argument('--apk',type=Path,help='Optional exact BullSuper APK source-pin validation')
    for name in ('connection','tx-handle','rx-handle'):
        p.add_argument('--'+name,type=lambda s:int(s,0),help='Explicit selected btsnoop connection/ATT handles')
    p.add_argument('--left',type=Path,help='Pinned left .153 package for payload comparison')
    p.add_argument('--right',type=Path,help='Pinned right .153 package for payload comparison')
    p.add_argument('--agent-side',choices=('left','right'),help='Explicit assumed physical Agent side in this capture')
    a=p.parse_args()
    try:
        candidate=(a.left,a.right,a.agent_side)
        require(all(x is None for x in candidate) or all(x is not None for x in candidate),'Provide --left, --right and --agent-side together')
        selection=(a.connection,a.tx_handle,a.rx_handle)
        require(all(x is None for x in selection) or all(x is not None for x in selection),'Provide all three btsnoop selectors')
        if a.connection is not None:
            from airreps.btsnoop_import import records,MAX_FILE
            with a.capture.open('rb') as f:
                raw=f.read(MAX_FILE+1)
            require(0<len(raw)<=MAX_FILE,'Invalid btsnoop size')
            r=analyze(records(raw,*selection))
            r.update(source='btsnoop_hci_uart',selected_connection=a.connection,selected_tx_handle=a.tx_handle,
                     selected_rx_handle=a.rx_handle,characteristic_uuid_mapping_verified=False)
        else:
            with a.capture.open('rb') as f:
                raw=f.read(MAX_INPUT+1)
            require(0<len(raw)<=MAX_INPUT,'Invalid capture size')
            r=analyze(json.loads(line) for line in raw.splitlines())
            r['source']='race_jsonl'
        r['capture_sha256']=hashlib.sha256(raw).hexdigest()
        if a.left is not None:
            from airreps.firmware_check import check
            checked=check(a.left,a.right)
            require(checked['target']=='V310.6.505.153','Only .153 candidate supported')
            packages={}
            for side,path in (('left',a.left),('right',a.right)):
                with path.open('rb') as f:
                    packages[side]=f.read(LENGTH+1)
                require(hashlib.sha256(packages[side]).hexdigest()==checked['package_sha256'][side],'Candidate changed during capture review')
            r['candidate_payload_comparison']=compare_candidate(r,packages,a.agent_side)
        if a.apk:
            from airreps.ex1562_lab import verify_source_only
            r['source_evidence']=verify_source_only(a.apk)
        print(json.dumps(r,indent=2))
        return 0 if r['all_frames_complete'] else 1
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
