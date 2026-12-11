"""Stateful, in-memory AB1562 update test harness.

No Bluetooth, sockets, adapter injection, or live device API. All request and
response bytes are synthetic fixtures from the existing codecs. The nominal
queue is a research model; unimplemented diagnostic stages are placeholders.
A complete virtual commit is not actual activation. No reset or restore.
"""
import hashlib
import struct

from airreps.airreps_fota import require
from airreps.bullsuper_queue import queue
from airreps import modern_control as control, modern_response as response
from airreps.fota_codec import PAGE, BLANK, padded_package, encode_page, decode_page
from airreps.workspace_status import START, SECTOR
from airreps.outbound_policy import validate

SIDES=('left','right')
FAULTS=('lost_before_apply','lost_after_apply','duplicate','wrong_route',
        'rejected','wrong_command','truncated','corrupt_request','wrong_readback')
ERASED=bytes((255,))*SECTOR


def sha(data):
    return hashlib.sha256(data).hexdigest()


class VirtualPair:
    """Private memory model, deliberately not interchangeable with BLE clients."""
    def __init__(self,packages,snapshots,agent):
        require(agent in SIDES and set(packages)==set(snapshots)==set(SIDES),'Invalid virtual pair')
        self.agent=agent
        self.targets={s:padded_package(packages[s]) for s in SIDES}
        self.memory={}
        for side in SIDES:
            initial=snapshots[side]
            require(type(initial) is bytes and len(initial)==len(self.targets[side]),
                    'Exact synthetic workspace required')
            self.memory[side]=bytearray(initial)
        self.states=dict.fromkeys(SIDES,'idle')
        self.committed=set()
        self.applied=0
        self.closed=False

    def apply(self,raw):
        require(not self.closed,'Virtual device closed')
        require(type(raw) is bytes and len(raw)>=6 and raw[:2]==bytes.fromhex('055a')
                and int.from_bytes(raw[2:4],'little')==len(raw)-4,'Invalid virtual frame')
        partner=raw[4:6]==bytes.fromhex('010d')
        inner=raw[8:] if partner else raw
        if partner:
            require(raw[6:8]==bytes.fromhex('0507'),'Wrong virtual relay')
        require(len(inner)>=6 and inner[:2]==bytes.fromhex('055a') and
                int.from_bytes(inner[2:4],'little')==len(inner)-4,'Invalid virtual inner frame')
        side=next(s for s in SIDES if s!=self.agent) if partner else self.agent
        cid=int.from_bytes(inner[4:6],'little')
        state=self.states[side]
        memory=self.memory[side]
        address=None
        if cid==0x0404:
            stage='erase'
            require(len(inner)==17,'Invalid virtual erase size')
            count,recipient,storage,address,length=struct.unpack('<BBBII',inner[6:])
            require((count,recipient,storage,length)==(1,255,0,SECTOR),'Invalid erase fixture fields')
            response.check_address(address,SECTOR)
            offset=address-START
            require(state=='unlocked' and offset+SECTOR<=len(memory),'Erase outside unlocked virtual region')
            memory[offset:offset+SECTOR]=ERASED
        elif cid==0x0402:
            stage='program'
            address,data=decode_page(raw,partner=partner)
            offset=address-START
            require(state=='unlocked' and offset+PAGE<=len(memory),'Program outside unlocked virtual region')
            require(memory[offset:offset+PAGE]==BLANK,'Virtual page is not erased')
            memory[offset:offset+PAGE]=data
        else:
            stages={v[0]:k for k,v in control.PROFILE_1562.items() if k!='detach_reset'}
            require(cid in stages,'Unsupported virtual command')
            stage=stages[cid]
            control.decode(raw,stage,partner=partner)
            if stage=='fota_start':
                require(state=='idle','Duplicate virtual start')
                self.states[side]='started'
            elif stage=='start_transaction':
                require(state=='started','Virtual start required')
                self.states[side]='transaction'
            elif stage=='unlock':
                require(state=='transaction','Virtual transaction required')
                self.states[side]='unlocked'
            elif stage=='check_integrity':
                require(state in ('unlocked','marked') and bytes(memory)==self.targets[side],
                        'Virtual device integrity rejected')
                if state=='unlocked':
                    self.states[side]='verified'
            elif stage=='write_state':
                require(state=='verified','Virtual integrity required before marker')
                self.states[side]='marked'
            elif stage=='commit':
                require(all(v in ('marked','committed') for v in self.states.values())
                        and side not in self.committed,'Both virtual sides must be marked')
                require(all(bytes(self.memory[s])==self.targets[s] for s in SIDES),
                        'Both virtual images must match')
                self.states[side]='committed'
                self.committed.add(side)
        self.applied+=1
        return response.synthetic_reply(stage,partner=partner,address=address)

    def readback(self,side):
        require(not self.closed and side in SIDES,'Virtual readback unavailable')
        return bytes(self.memory[side])


class SimulatedCrash(RuntimeError):
    """Abrupt test interruption; do not append a terminal record."""


CRASH_POINTS=('before_apply','after_apply','after_confirm')


def run(packages,hashes,snapshots,agent,*,background=False,commit=False,
        fault_at=None,fault=None,needs_filesystem=False,journal_path=None,
        crash_at=None,crash_point=None,original_images=None,original_hashes=None,
        recovery_fault_side=None):
    require((crash_at is None and crash_point is None) or
            (journal_path is not None and type(crash_at) is int and crash_at>0
             and crash_point in CRASH_POINTS and fault is None and fault_at is None),
            'Invalid virtual crash context')
    require((original_images is None and original_hashes is None and recovery_fault_side is None) or
            (original_images is not None and original_hashes is not None and
             recovery_fault_side in (None,*SIDES)), 'Invalid virtual recovery context')
    from airreps import virtual_journal
    from airreps.virtual_recovery import validate_baseline
    if original_images is not None:
        validate_baseline(original_images,original_hashes)
    kwargs=dict(background=background,commit=commit,fault_at=fault_at,fault=fault,
                needs_filesystem=needs_filesystem,crash_at=crash_at,crash_point=crash_point,
                original_images=original_images,original_hashes=original_hashes,
                recovery_fault_side=recovery_fault_side)
    if journal_path is None:
        return _run(packages,hashes,snapshots,agent,**kwargs)
    require(set(packages)==set(hashes)==set(snapshots)==set(SIDES) and
            all(sha(packages[s])==hashes[s] for s in SIDES),'Virtual package hash mismatch')
    with virtual_journal.Journal(journal_path,packages,hashes,snapshots,agent,
                                 background,commit,needs_filesystem) as journal:
        require(crash_at is None or crash_at<=len(journal.header['plan']),'Crash index outside plan')
        report=_run(packages,hashes,snapshots,agent,journal=journal,**kwargs)
        journal.finish(report)
        head=journal.head
    retained=virtual_journal.inspect(journal_path,expected_head=head,packages=packages,snapshots=snapshots)
    require(retained['confirmed_exchanges']==report['confirmed_exchanges'] and
            retained['host_confirmed_commit_sides']==report['host_confirmed_commit_sides'],
            'Retained virtual journal differs from host evidence')
    report['retained_journal']=retained
    return report


def _run(packages,hashes,snapshots,agent,*,background=False,commit=False,
         fault_at=None,fault=None,needs_filesystem=False,journal=None,
         crash_at=None,crash_point=None,original_images=None,original_hashes=None,
         recovery_fault_side=None):
    """Execute a single virtual transaction; no external transport accepted.

    Fault index counts exchanges, not queue stages. Even loss before applying
    is indistinguishable to the host from loss afterwards. Stop permanently
    on ambiguity. Full padded readback is a separate host observation.
    """
    require(set(packages)==set(hashes)==set(snapshots)==set(SIDES),'Both sides required')
    require(all(type(v) is bool for v in (background,commit,needs_filesystem)),'Invalid context')
    require((fault is None and fault_at is None) or
            (fault in FAULTS and type(fault_at) is int and fault_at>0),'Invalid fault')
    require(all(sha(packages[s])==hashes[s] for s in SIDES),'Virtual package hash mismatch')
    device=VirtualPair(packages,snapshots,agent)
    targets={s:padded_package(packages[s]) for s in SIDES}
    dirty={};pages={};verified=set();confirmed_commits=set()
    attempted=confirmed=0
    failure=None
    pending=None
    digest=hashlib.sha256()
    completed=[]
    def exchange(raw,stage,row,address=None):
        nonlocal attempted,confirmed,pending
        partner=row['role']=='partner'
        # Every mutation fixture must remain outside the live allowlist.
        try:
            validate(raw)
        except ValueError:
            pass
        else:
            raise ValueError('Virtual mutation passed outbound policy')
        attempted+=1
        pending=dict(exchange=attempted,stage=stage,side=row['side'],address=address)
        if journal is not None:
            journal.begin(pending,raw)
        if crash_at==attempted and crash_point=='before_apply':
            raise SimulatedCrash('Virtual interruption before apply')
        current=fault if fault_at==attempted else None
        if current=='wrong_readback' and stage!='check_integrity':
            raise ValueError('Readback fault must target integrity exchange')
        if current=='lost_before_apply':
            raise ValueError('No virtual confirmation')
        if current=='corrupt_request':
            raw=raw[:-1]
        if current=='rejected':
            replies=response.synthetic_reply(stage,partner=partner,address=address,status=255)
        else:
            replies=device.apply(raw)
        if crash_at==attempted and crash_point=='after_apply':
            raise SimulatedCrash('Virtual interruption after apply')
        if current=='lost_after_apply':
            raise ValueError('No virtual confirmation')
        if current=='duplicate':
            replies=replies+(replies[-1],)
        if current=='wrong_route':
            replies=response.synthetic_reply(stage,partner=not partner,address=address)
        if current=='wrong_command':
            last=replies[-1]
            replies=replies[:-1]+(last[:4]+bytes((last[4]^1,))+last[5:],)
        if current=='truncated':
            replies=replies[:-1]+(replies[-1][:-1],)
        response.confirm(replies,stage,partner=partner,address=address)
        if stage=='check_integrity':
            readback=device.readback(row['side'])
            if current=='wrong_readback':
                readback=bytes((readback[0]^1,))+readback[1:]
            require(readback==targets[row['side']],'Virtual host readback mismatch')
            verified.add(row['side'])
        if stage=='commit':
            confirmed_commits.add(row['side'])
        if journal is not None:
            journal.confirm(pending)
        confirmed+=1
        digest.update(hashlib.sha256(raw).digest())
        pending=None
        if crash_at==attempted and crash_point=='after_confirm':
            raise SimulatedCrash('Virtual interruption after confirmation')
    def process(phase):
        for row in queue(phase,agent,background=background):
            side,stage=row['side'],row['stage']
            partner=row['role']=='partner'
            if stage=='compare_partition':
                initial=device.readback(side)
                target=targets[side]
                dirty[side]=[i for i in range(0,len(target),SECTOR)
                             if initial[i:i+SECTOR] not in (ERASED,target[i:i+SECTOR])]
                pages[side]=[i for base in range(0,len(target),SECTOR)
                             if initial[base:base+SECTOR]!=target[base:base+SECTOR]
                             for i in range(base+SECTOR-PAGE,base-1,-PAGE)
                             if target[i:i+PAGE]!=BLANK]
            elif stage=='erase':
                require(side in dirty,'Virtual comparison missing')
                for offset in dirty[side]:
                    address=START+offset
                    exchange(response.erase_request(address,partner=partner),stage,row,address)
            elif stage=='program':
                require(side in pages,'Virtual comparison missing')
                for offset in pages[side]:
                    address=START+offset
                    exchange(encode_page(address,targets[side][offset:offset+PAGE],partner=partner),
                             stage,row,address)
            elif stage in response.SUPPORTED:
                if stage=='write_state':
                    require(side in verified,'Host readback required before marker')
                if stage=='commit':
                    require(verified==set(SIDES),'Host readback required on both sides')
                exchange(control.encode(stage,partner=partner),stage,row)
            elif stage=='query_state':
                require(all(v=='marked' for v in device.states.values()),'Virtual markers missing')
            else:
                require(stage in ('battery','available_destinations','query_partition',
                                  'erase_status','suspend_dsp'),'Unknown virtual stage')
            completed.append(dict(phase=phase,stage=stage,side=side,
                                  evidence='synthetic_observation_or_placeholder' if stage not in response.SUPPORTED else 'virtual_exchange'))
    transfer_complete=False
    commit_complete=False
    try:
        process('transfer')
        transfer_complete=True
        if commit and not needs_filesystem:
            process('commit')
            commit_complete=confirmed_commits==set(SIDES)
        require(fault_at is None or attempted>=fault_at,'Fault index not reached')
    except ValueError as exc:
        failure=str(exc)
    finally:
        device.closed=True
    report=dict(scope='stateful_virtual_update_only',agent=agent,package_sha256=dict(hashes),
                transfer_complete=transfer_complete,virtual_commit_complete=commit_complete and failure is None,
                filesystem_blocks_commit=commit and needs_filesystem,failed=failure,
                pending_exchange=pending,attempted_exchanges=attempted,confirmed_exchanges=confirmed,
                completed_stages=completed,confirmed_request_digest_chain=digest.hexdigest(),
                host_readback_sides=sorted(verified),host_confirmed_commit_sides=sorted(confirmed_commits),
                host_outcome_ambiguous=pending is not None,
                # Device oracle is visible for tests only, never used to resume.
                virtual_oracle=dict(applied_exchanges=device.applied,states=dict(device.states),
                                    memory_matches={s:bytes(device.memory[s])==targets[s] for s in SIDES}),
                transport_closed=True,automatic_retries=0,resume_allowed=False,
                actual_device_verified=False,activation_verified=False,reset_executed=False,
                recovery_verified=False,flash_allowed=False)
    if original_images is not None:
        from airreps.virtual_recovery import trial
        report['privileged_virtual_recovery_trial']=trial(original_images,original_hashes,
                    {s:bytes(device.memory[s]) for s in SIDES},targets,device.committed,
                    fault_side=recovery_fault_side)
    return report


def exercise():
    # One nonblank page per side; dirty first sector ensures erase is exercised.
    packages={'left':b'L'*PAGE,'right':b'R'*PAGE}
    hashes={s:sha(v) for s,v in packages.items()}
    snapshots={s:bytes(SECTOR) for s in SIDES}
    cases=stopped=0
    for agent in SIDES:
        nominal=run(packages,hashes,snapshots,agent,commit=True)
        require(nominal['virtual_commit_complete'] and nominal['failed'] is None,'Nominal virtual run failed')
        for i in range(1,nominal['attempted_exchanges']+1):
            for fault in FAULTS[:-1]:
                r=run(packages,hashes,snapshots,agent,commit=True,fault_at=i,fault=fault)
                require(r['failed'] is not None and r['attempted_exchanges']==i
                        and r['confirmed_exchanges']==i-1 and not r['virtual_commit_complete']
                        and r['automatic_retries']==0 and r['transport_closed'],
                        'Virtual failure did not stop')
                cases+=1
                stopped+=1
        # Two transfer integrity checks and two repeated commit integrity checks.
        for i in (6,13,15,16):
            r=run(packages,hashes,snapshots,agent,commit=True,fault_at=i,fault='wrong_readback')
            require(r['failed']=='Virtual host readback mismatch' and not r['virtual_commit_complete'],
                    'Virtual readback fault not stopped')
            cases+=1
            stopped+=1
    return dict(fault_cases=cases,stopped=stopped,nominal_pairs=2,automatic_retries=0,
                live_transport_implemented=False,flash_allowed=False)
