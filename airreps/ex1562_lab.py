"""Integrated offline Ex1562 transfer laboratory.

The nominal queue comes from pinned BullSuper observations. The memory and
page-confirmation model is the existing LEGACY simulator, not a BullSuper
wire implementation. No real responses, calls, activation, or recovery.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps import bullsuper_factory as factory, bullsuper_settings as settings
from airreps import bullsuper_queue as queues, bullsuper_skip as skip
from airreps import bullsuper_states as states
from airreps.firmware_check import check
from airreps.firmware_diff import load_original
from airreps.fota_codec import padded_package
from airreps.workspace_compare import compare, synthetic_snapshots
from airreps.erase_model import prepare
from airreps.fota_replay import replay

SIDES=('left','right')
SCENARIOS=('unknown','erased','matching_prefix','identical','dirty')
BLOCKERS=('actual_s505_manager_and_upgrade_path_unverified',
          'modern_race_program_and_integrity_profiles_unverified',
          'live_partial_skip_and_workspace_freshness_unverified',
          'physical_power_and_filesystem_requirement_unverified',
          'activation_and_post_reset_version_unverified','recovery_unverified')



# Observed command constructor/relay metadata in the pinned BullSuper primary
# DEX. These are evidence pins, not an implementation of the modern protocol.
SINGLE=factory.FOTA+'stage/forSingle/'
TWS=factory.FOTA+'stage/forTws/'
PACKET_PINS={
 SINGLE+'FotaStage_00_GetBattery;->genRacePackets()V':'72e6e77e8199fdf18949a546fcd6918a145d3f9a49dd7767447901a184fc2f6c',
 TWS+'RaceCmdTwsGetBattery;-><init>([B)V':'0d17497a753e42305bd1332842fc5785f9a8dc78547fd86fbfd2448c803e6d2f',
 SINGLE+'FotaStage_00_GetVersion;->genRacePackets()V':'9e4e057cc2b1382dd3287d16c3ea918d47209345bc5af3650b5a853ee2d972fa',
 SINGLE+'FotaStage_00_QueryPartitionInfo;->createRacePacket()Lcom/airoha/libbase/RaceCommand/packet/RacePacket;':'4a1d092de49a1596a7aa3a01c3f3f219a8a940397547e3dce4a3b4e6ccf0f341',
 SINGLE+'FotaStage_00_QueryState;->createRacePacket()Lcom/airoha/libbase/RaceCommand/packet/RacePacket;':'d69a15736bdb48f483c25593f17d4abc703b39c191d92683c7b242e28c79f26d',
 TWS+'QueryPartitionInfo;->toRaw()[B':'c039826db2959fac48c35298d953b9059625ebe8045cc41e71524f4b1f8a7c77',
 TWS+'FotaStage_00_GetBatteryRelay;-><init>(Lcom/airoha/libfota1562/Airoha1562FotaMgr;)V':'7d560da4cd9bb35b438b4658b1d3319c01ded51d8f3c1bfb6a49c1a19dcae6a9',
 TWS+'FotaStage_00_GetVersionRelay;-><init>(Lcom/airoha/libfota1562/Airoha1562FotaMgr;[B)V':'cf5167b57bff77a4761c5a8610a545006964cd3b17efc5ee8fe4e31ec15c2595',
 TWS+'FotaStage_00_QueryPartitionInfoRelay;-><init>(Lcom/airoha/libfota1562/Airoha1562FotaMgr;[Lcom/airoha/libfota1562/stage/forTws/QueryPartitionInfo;)V':'28dfcccb4a8ef429d4ed04202ba5374f18ce9a91a1ef555a5911e5647594ba0d',
 TWS+'FotaStage_00_QueryStateRelay;-><init>(Lcom/airoha/libfota1562/Airoha1562FotaMgr;[B)V':'60b19cd9668d7604a3423d838edc169b851465de0637ba4e201ccb78ff8f9c18',
 SINGLE+'FotaStage_04_CheckIntegrityStorage;->genRacePackets()V':'e75c29d8a7abd55fef6979ceb139e73cda1bbb7ba4ec6416cb16ba17365f8834',
}


def diagnostic_protocol_crosscheck():
    """Compare observed command IDs and payload field layouts, not execution."""
    from airreps.airreps_fota import QUERIES
    from airreps.telemetry import REQUEST, PARTNER_REQUEST
    from airreps.outbound_policy import validate
    rows=[]
    for name,cid,layout in (
        ('battery',0x0cd6,'single role byte zero'),
        ('version',0x1c07,'recipient count and recipients'),
        ('tws_partition',0x1c00,'record count and recipient/partition ID pairs'),
        ('state',0x1c04,'recipient count and recipients')):
        direct=REQUEST if name=='battery' else QUERIES[name]
        relay=PARTNER_REQUEST if name=='battery' else QUERIES[name+'_partner']
        require(validate(direct)==validate(relay)=='diagnostic','Diagnostic policy mismatch')
        require(direct[:2]==bytes.fromhex('055a') and int.from_bytes(direct[4:6],'little')==cid,
                'Observed diagnostic command ID mismatch')
        payload=direct[6:]
        if name=='battery':
            require(payload==bytes.fromhex('00'),'Battery payload differs from observed constructor')
        elif name=='tws_partition':
            require(bool(payload) and len(payload)==1+2*payload[0],
                    'Partition query record count mismatch')
        else:
            require(bool(payload) and len(payload)==1+payload[0],'Recipient count mismatch')
        require(relay[4:8]==bytes.fromhex('010d0507') and relay[8:]==direct,
                'Existing relay request mismatch')
        rows.append(dict(query=name,command_id=f'0x{cid:04x}',constructor_field_layout=layout,
                         existing_direct_request_consistent=True,
                         existing_relay_command_id_consistent=True))
    return dict(scope='static_constructor_crosscheck_against_existing_diagnostic_allowlist',
                rows=rows,source_method_pins=len(PACKET_PINS),
                sdk_relay_wrapper_serialization_verified=False,
                sdk_response_parser_equivalence_verified=False,
                modern_integrity_profile_verified=False,
                modern_program_profile_verified=False,flash_allowed=False)


def merged_pins():
    result={}
    for group in (factory.PINS,settings.PINS,queues.PINS,skip.PINS,PACKET_PINS):
        for sig,digest in group.items():
            require(sig not in result or result[sig]==digest,'Conflicting research method pins')
            result[sig]=digest
    return result


def model(packages,hashes,agent,*,scenarios=None,background=False,
          needs_filesystem=False,interrupt_at=None,program_fault_side=None):
    """Run one nominal transfer against synthetic bytes only.

    Ordinary control stages are placeholders, never synthetic device ACKs.
    No SDK skip label is used to omit a queue object. Full padded readback
    is required even when no pages need programming. No commit/reset phase
    is entered. Hypothetical paired state is evaluated only after both
    sides pass synthetic data checks.
    """
    require(set(packages)==set(hashes)==set(SIDES),'Both physical packages required')
    require(agent in SIDES and type(needs_filesystem) is bool and type(background) is bool,
            'Invalid hypothetical context')
    scenarios=dict.fromkeys(SIDES,'erased') if scenarios is None else scenarios
    require(isinstance(scenarios,dict) and set(scenarios)==set(SIDES) and
            all(x in SCENARIOS for x in scenarios.values()),'Invalid synthetic scenarios')
    require(program_fault_side is None or program_fault_side in SIDES,'Invalid injected fault side')
    rows=queues.queue('transfer',agent,background=background)
    require(interrupt_at is None or type(interrupt_at) is int and 1<=interrupt_at<=len(rows),
            'Invalid interruption index')
    require(interrupt_at is None or program_fault_side is None,'Choose one injected failure')
    snapshots={}
    for side in SIDES:
        padded_package(packages[side])
        require(hashlib.sha256(packages[side]).hexdigest()==hashes[side],'Package digest mismatch')
        snapshots[side]=synthetic_snapshots(packages[side])[scenarios[side]]
    comparisons={}
    prepared={}
    erasures={}
    transfers={}
    verified=set()
    marked=set()
    completed=[]
    failure=None
    for row in rows:
        side,stage=row['side'],row['stage']
        if row['index']==interrupt_at:
            failure=dict(index=row['index'],side=side,stage=stage,reason='synthetic_stage_interruption')
            break
        kind='unexecuted_control_placeholder'
        if stage=='compare_partition':
            c=compare(packages[side],snapshots[side])
            comparisons[side]=c
            if not c['model_resolved']:
                failure=dict(index=row['index'],side=side,stage=stage,reason='unknown_synthetic_workspace')
                break
            kind='synthetic_workspace_comparison'
        elif stage=='erase':
            require(side in comparisons,'Comparison must precede preparation')
            memory,e=prepare(packages[side],snapshots[side])
            erasures[side]=e
            require(memory is not None and e['preparation_complete'] and
                    e['confirmed_erase_sectors']==comparisons[side]['modeled_erase_sectors'],
                    'Synthetic preparation mismatch')
            prepared[side]=memory
            kind='synthetic_sector_preparation'
        elif stage=='program':
            require(side in prepared,'Preparation must precede replay')
            p=replay(packages[side],partner=row['role']=='partner',
                     fault='wrong_readback' if side==program_fault_side else None,
                     prepared_workspace=prepared[side])
            transfers[side]=p
            if not p['replay_complete'] or not p['simulated_readback_verified']:
                failure=dict(index=row['index'],side=side,stage=stage,reason='synthetic_readback_failed')
                break
            require(p['confirmed_pages']==p['expected_pages']==p['requests_attempted']==
                    comparisons[side]['modeled_program_pages'] and
                    p['reconstructed_package_sha256']==hashes[side] and p['automatic_retries']==0,
                    'Synthetic programming evidence mismatch')
            kind='legacy_page_replay_only'
        elif stage=='check_integrity':
            require(side in transfers and transfers[side]['simulated_readback_verified'] and
                    transfers[side]['reconstructed_package_sha256']==hashes[side],
                    'Synthetic integrity missing')
            verified.add(side)
            kind='synthetic_readback_digest_check'
        elif stage=='write_state':
            require(side in verified,'Cannot model mark before synthetic integrity')
            marked.add(side)
            kind='synthetic_marker_only'
        elif stage=='query_state':
            require(verified==marked==set(SIDES),'Both sides must pass synthetic checks')
            kind='unexecuted_state_query_placeholder'
        completed.append(dict(row,evidence_kind=kind))
    complete=failure is None and len(completed)==len(rows) and verified==marked==set(SIDES)
    handler=states.evaluate(states.TRANSFER,states.TRANSFER,manager='ex',
                            needs_filesystem=needs_filesystem) if complete else None
    # SDK callbacks are observations. Even a 100% transfer callback does not
    # establish readiness to apply. Filesystem handling remains a separate gap.
    return dict(scope='offline_ex1562_nominal_transfer_with_legacy_memory_replay',
                agent=agent,background=background,synthetic_scenarios=scenarios,
                package_sha256=dict(hashes),nominal_stage_count=len(rows),
                modeled_prefix=completed,failed_stage=failure,
                synthetic_transfer_complete=complete,synthetic_integrity_sides=sorted(verified),
                synthetic_marker_sides=sorted(marked),comparisons=comparisons,
                erase_models=erasures,page_models=transfers,
                hypothetical_post_transfer_handler=handler,
                hypothetical_needs_filesystem=needs_filesystem,
                filesystem_transfer_modeled=False,modern_wire_protocol_verified=False,
                control_stages_executed=False,actual_device_state_verified=False,
                sdk_partial_skip_applied=False,commit_or_reset_executed=False,
                automatic_retries=0,resume_verified=False,activation_verified=False,
                recovery_verified=False,flash_allowed=False,blockers=list(BLOCKERS))


def exercise():
    packages={'left':b'A'*4096+b'B'*512,'right':b'C'*4096+b'D'*512}
    hashes={s:hashlib.sha256(b).hexdigest() for s,b in packages.items()}
    successful=failed=0
    cases=0
    for agent in SIDES:
        for background in (False,True):
            for a in SCENARIOS:
                for b in SCENARIOS:
                    r=model(packages,hashes,agent,background=background,
                            scenarios={'left':a,'right':b})
                    require(r['synthetic_transfer_complete']==('unknown' not in (a,b)),
                            'Unexpected synthetic snapshot outcome')
                    successful+=r['synthetic_transfer_complete']
                    failed+=not r['synthetic_transfer_complete']
                    cases+=1
            for i in range(1,len(queues.queue('transfer',agent,background=background))+1):
                r=model(packages,hashes,agent,background=background,interrupt_at=i)
                require(not r['synthetic_transfer_complete'] and r['failed_stage']['index']==i
                        and len(r['modeled_prefix'])==i-1,'Unexpected synthetic interruption outcome')
                failed+=1
                cases+=1
            for side in SIDES:
                r=model(packages,hashes,agent,background=background,program_fault_side=side)
                require(not r['synthetic_transfer_complete'] and r['failed_stage']['side']==side,
                        'Unexpected synthetic readback outcome')
                failed+=1
                cases+=1
    return dict(cases=cases,synthetic_transfer_complete=successful,stopped=failed,
                flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test',action='store_true',help='Run synthetic matrix without any input files')
    for name in ('apk','archive','left','right'):
        p.add_argument(name,type=Path,nargs='?')
    a=p.parse_args()
    try:
        paths=(a.apk,a.archive,a.left,a.right)
        if a.self_test:
            require(all(x is None for x in paths),'Self-test accepts no files')
            print(json.dumps(exercise(),indent=2))
            return 0
        require(all(x is not None for x in paths),'Provide APK, original archive and both firmware files')
        evidence=factory.source_check(a.apk,pins=merged_pins(),offer_sites=queues.OFFER_SITES)
        checked=check(a.left,a.right)
        require(checked['target']=='V310.6.505.153','Only .153 has the existing target backup coverage')
        load_original(a.archive)
        packages={}
        for side,path in zip(SIDES,(a.left,a.right)):
            with path.open('rb') as f:
                from airreps.workspace_status import LENGTH
                packages[side]=f.read(LENGTH+1)
        hashes=checked['package_sha256']
        runs=[model(packages,hashes,agent) for agent in SIDES]
        require(all(r['synthetic_transfer_complete'] for r in runs),'Nominal synthetic model failed')
        print(json.dumps(dict(source_check=evidence,target=checked['target'],
            diagnostic_protocol_crosscheck=diagnostic_protocol_crosscheck(),
            package_sha256=hashes,original_archive_integrity_checked=True,
            erased_workspace_assumed_for_nominal_runs=True,
            nominal_runs=runs,synthetic_fault_matrix=exercise(),
            modern_update_verified=False,flash_allowed=False,blockers=list(BLOCKERS)),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
