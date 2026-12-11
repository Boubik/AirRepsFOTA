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
from airreps import activation_model as activation
from airreps import modern_control as modern
from airreps import modern_response as responses
from airreps import virtual_update, virtual_journal, virtual_recovery
from airreps.firmware_check import check
from airreps.firmware_diff import load_original
from airreps.fota_codec import padded_package
from airreps.workspace_compare import compare, synthetic_snapshots
from airreps.erase_model import prepare, FAULTS as ERASE_FAULTS
from airreps.fota_replay import replay, FAULTS as PROGRAM_FAULTS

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



# Exact method bodies inspected in the supplied BullSuper primary DEX.
W=SINGLE+'FotaStage_12_WriteFlash;->'
WR=TWS+'FotaStage_22_WriteFlashRelay;->'
I=SINGLE+'FotaStage_04_CheckIntegrityStorage;->'
IR=TWS+'FotaStage_04_CheckIntegrityStorageRelay;->'
B=factory.FOTA+'stage/FotaStage;->'
MGR='(Lcom/airoha/libfota1562/Airoha1562FotaMgr;)V'
PKT='Lcom/airoha/libbase/RaceCommand/packet/RacePacket;'
STATUS='Lcom/airoha/libbase/RaceCommand/packet/PacketStatusEnum;'
STORAGE_PINS={
 W+'genRacePackets()V':'03943306b153d2fd29d401ba213aed4a6ffd08af7fb6ad8c2712983a1a7f1b51',
 W+'isCompleted()Z':'f30b5b68286774bb394411de52999c7dbe478252315e91e9f4047d05705bf2fd',
 W+'parsePayloadAndCheckCompeted(I[BBI)'+STATUS:'bd3a5ec8968801f1f167ac91712b667b08a9f751d90e74d4f731899b815a440f',
 W+'placeCmd('+PKT+'Ljava/lang/String;)V':'2e34c25d2b888ca5f5c462d30503ccde97e20787307b6641c2199d47fbd4d3cf',
 W+'<init>'+MGR:'b1132844f639b279eab217492286fee930ab1f53a498aced915d3d803a5cd68f',
 WR+'<init>'+MGR:'16138b92af9278854a2f7a739d8002a6f48567b3cbd6ce3593a279a6bcedd97d',
 WR+'placeCmd('+PKT+'Ljava/lang/String;)V':'9c77be46672746205305d4b82d92fc772c02dacef5653bc9a140ea9ff120cfc6',
 factory.FOTA+'cmd/RaceCmdStoragePageProgram;-><init>(BB[Lcom/airoha/libfota1562/model/StoragePageData;)V':'1a9cc8df43daec84cc9c3ea91962c8df9124392ee060f11db30ff00cdd24ff36',
 factory.FOTA+'model/StoragePageData;-><init>(B[B[B)V':'cecc9d8979f50c57c006cc7a79a696eb1f870177f6041d411e038696355f878a',
 factory.FOTA+'model/StoragePageData;->toRaw()[B':'e3401a1ea233b0b808208d9bb49e1196add44087792b400c10ac7442120dc3a8',
 B+'createWrappedRelayPacket('+PKT+')'+PKT:'33f3db0f44bef7038fd9af29605619e1771f24249cd192bfa81c99c81651bc3c',
 B+'parsePayloadAndCheckCompeted(I[BBI)'+STATUS:'568d6d7e114daec6b7e492d921404b23bc4cdd70b06fff7ec7814604e18b40a9',
 B+'updatePacketStatus(B)'+STATUS:'3ca1dd302ea31e1faac36bc67316d815072e917eb45a2cc02dc006209a72a90f',
 I+'<init>'+MGR:'8fd43ac9bf2c559ff2ecf5eb010d6904233918e82e1b765dafe5215cf68817fb',
 I+'placeCmd('+PKT+')V':'bdbfe73ee23cb03055c02c02a69c2bbdf7c2516e3eb12b176555989efb86a00a',
 IR+'<init>'+MGR:'30fcc22e2a7c1a377a423060d4b1e69e1d7f72353f64316bedeaab2e47246a94',
 IR+'placeCmd('+PKT+')V':'e42e2bd74cc5f2fc77adfb3eca47f9d28b9d581d748068a9cefee485fb441105',
}


def storage_protocol_observations():
    """Static source facts; no modern write serializer or live acceptance."""
    return dict(scope='static_bullsuper_storage_stage_observations',
        source_method_pins=len(STORAGE_PINS),
        page_program=dict(single_page_stage_observed=True,crc8_reference_observed=True,
            partition_storage_type_read_from_record=True,address_keyed_packet_map=True,
            completion_checks_packet_map_status=True,
            sdk_status_values_marked_success=['0x00','0xd0','0xd1'],
            sdk_success_proves_data_written=False,
            duplicate_confirmation_safety_verified=False),
        integrity=dict(recipient_storage_pair_list_observed=True,
            inherited_generic_status_handler=True,host_digest_in_stage_request_observed=False,
            host_readback_comparison_in_stage_observed=False),
        relay_destination_selected_by_manager=True,
        crc_algorithm_equivalence_verified=False,modern_program_profile_verified=False,
        modern_integrity_profile_verified=False,actual_device_verified=False,flash_allowed=False)



# Pinned source evidence for the actual AB1562 stage's serialization path.
# The shared RacePacket class also exposes a FOTA-mode serializer used by
# other families; its presence alone does not establish AB1562 use.
RP='Lcom/airoha/libbase/RaceCommand/packet/RacePacket;->'
FRAMING_PINS={
 RP+'getRaw()[B':'8004d7a616383e53bb1505d61d46b879120a1ec4f700b34f453a1cfe8bfb6d31',
 RP+'getRaw(B)[B':'057c21ea49341213f9d18575dd3dfe287e93a59b64af95bb8b2823475258a1fd',
 RP+'getRawFotaMode()[B':'12b0583f13347d66ed6cd0cea4ae8188ac3a9f28804ed7a971ee6161d5d5c58e',
 RP+'getRawMmiMode()[B':'8004d7a616383e53bb1505d61d46b879120a1ec4f700b34f453a1cfe8bfb6d31',
 RP+'setIsFotaStarted(Z)V':'2147986714f415b68490a66ffcae8482f2a83f31f463fb82a1f121145f3d0a87',
 factory.FOTA+'stage/FotaStage;->getData()[B':'022013329c987894eb589d17338f6e07fda8575295bcee0aa9bb7edfdb016774',
 'Lcom/airoha/libbase/relay/RaceCmdRelayPass;-><init>(Lcom/airoha/libbase/relay/Dst;Lcom/airoha/libbase/RaceCommand/packet/RacePacket;)V':'dcd015bba45330307db2b9f19968f4b68395c882808a567933471ac21735c113',
 'Lcom/airoha/libbase/relay/Dst;->toRaw()[B':'67c17c6a71f74e2da9c34f57fc3e2df2ffbd851ed11efa2940d95f6b27545755',
 'Lcom/airoha/liblinker/host/TxScheduler;->process()V':'f3fa140a0dddf308be5852b467ef28506e27c9396a7bfd6516337cc5233aef5d',
}


def framing_observations():
    return dict(scope='static_ab1562_stage_serialization_evidence',
                source_method_pins=len(FRAMING_PINS),
                stage_getData_calls='RacePacket.getRaw()',
                relay_inner_serialization_calls='RacePacket.getRaw()',
                getRaw_delegates_with_zero_header_modifier=True,
                shared_fota_mode_serializer_exists=True,
                inspected_stage_uses_shared_fota_mode_serializer=False,
                scheduler_calls_getData_interface=True,
                scheduler_lock_timer_argument_ms=20000,
                scheduler_lock_is_not_response_deadline=True,
                runtime_transport_bytes_verified=False,
                live_fota_mode_verified=False,flash_allowed=False)


def verify_source_only(apk):
    """Use the exact existing integrated source profile without private FW files."""
    evidence=factory.source_check(apk,pins=merged_pins(),offer_sites=queues.OFFER_SITES)
    return dict(scope='offline_integrated_apk_source_check',source_check=evidence,
                diagnostic_protocol_crosscheck=diagnostic_protocol_crosscheck(),
                storage_protocol_observations=storage_protocol_observations(),
                activation_source_observations=activation.observations(),
                framing_source_observations=framing_observations(),
                modern_control_crosscheck=modern.crosscheck(),
                modern_response_observations=responses.observations(),
                candidate_packages_checked=False,backup_archive_checked=False,
                live_protocol_verified=False,recovery_verified=False,flash_allowed=False)


def merged_pins():
    result={}
    for group in (factory.PINS,settings.PINS,queues.PINS,skip.PINS,PACKET_PINS,STORAGE_PINS,activation.PINS,FRAMING_PINS,modern.PINS,responses.PINS):
        for sig,digest in group.items():
            require(sig not in result or result[sig]==digest,'Conflicting research method pins')
            result[sig]=digest
    return result


def model(packages,hashes,agent,*,scenarios=None,background=False,
          needs_filesystem=False,interrupt_at=None,program_fault_side=None,
          program_fault='wrong_readback',erase_fault_side=None,erase_fault=None):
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
    require(program_fault in PROGRAM_FAULTS and (program_fault_side is not None or program_fault=='wrong_readback'),
            'Invalid program fault')
    require((erase_fault_side is None and erase_fault is None) or
            (erase_fault_side in SIDES and erase_fault in ERASE_FAULTS), 'Invalid erase fault')
    require(sum(x is not None for x in (interrupt_at,program_fault_side,erase_fault_side))<=1,
            'Choose one injected failure')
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
            injected=erase_fault if side==erase_fault_side else None
            memory,e=prepare(packages[side],snapshots[side],fault=injected,
                             fault_at=1 if injected else None)
            erasures[side]=e
            if not e['preparation_complete']:
                failure=dict(index=row['index'],side=side,stage=stage,reason='synthetic_erase_failed')
                break
            require(memory is not None and e['preparation_complete'] and
                    e['confirmed_erase_sectors']==comparisons[side]['modeled_erase_sectors'],
                    'Synthetic preparation mismatch')
            # Verify the synthetic erase request/response fixtures for confirmed sectors.
            from airreps.workspace_status import START,SECTOR
            partner=row['role']=='partner'
            digest=hashlib.sha256()
            for sector in e['confirmed_sector_indices']:
                address=START+sector*SECTOR
                fixture=responses.erase_fixture_evidence(address,partner=partner)
                digest.update(bytes.fromhex(fixture['request_sha256']))
                responses.confirm(responses.synthetic_reply('erase',partner=partner,address=address),
                                  'erase',partner=partner,address=address)
            e['synthetic_erase_fixture_count']=len(e['confirmed_sector_indices'])
            e['synthetic_erase_fixture_digest_chain']=digest.hexdigest()
            prepared[side]=memory
            kind='synthetic_sector_preparation'
        elif stage=='program':
            require(side in prepared,'Preparation must precede replay')
            injected=program_fault if side==program_fault_side else None
            p=replay(packages[side],partner=row['role']=='partner',
                     fault=injected,fault_at=1 if injected not in (None,'wrong_readback') else None,
                     prepared_workspace=prepared[side])
            transfers[side]=p
            if not p['replay_complete'] or not p['simulated_readback_verified']:
                failure=dict(index=row['index'],side=side,stage=stage,reason='synthetic_readback_failed' if injected=='wrong_readback' else 'synthetic_program_failed')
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
        entry=dict(row,evidence_kind=kind)
        if stage in modern.PROFILE_1562:
            partner=row['role']=='partner'
            entry['offline_request_fixture']=modern.fixture_evidence(stage,partner=partner)
            if stage in responses.SUPPORTED:
                entry['synthetic_response_fixture']=responses.confirm(responses.synthetic_reply(stage,partner=partner),
                                                                     stage,partner=partner)
        completed.append(entry)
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


def exercise_storage_faults():
    packages={'left':b'A'*4096,'right':b'B'*4096}
    hashes={s:hashlib.sha256(b).hexdigest() for s,b in packages.items()}
    cases=0
    for agent in SIDES:
        for background in (False,True):
            for side in SIDES:
                for fault in ERASE_FAULTS:
                    r=model(packages,hashes,agent,background=background,
                            scenarios=dict.fromkeys(SIDES,'dirty'),
                            erase_fault_side=side,erase_fault=fault)
                    require(r['failed_stage']['stage']=='erase' and r['failed_stage']['side']==side
                            and side not in r['page_models'] and not r['synthetic_transfer_complete']
                            and r['automatic_retries']==0 and not r['flash_allowed'],
                            'Unexpected synthetic erase fault outcome')
                    cases+=1
                for fault in PROGRAM_FAULTS:
                    r=model(packages,hashes,agent,background=background,
                            program_fault_side=side,program_fault=fault)
                    require(r['failed_stage']['stage']=='program' and r['failed_stage']['side']==side
                            and side not in r['synthetic_marker_sides']
                            and not r['synthetic_transfer_complete'] and r['automatic_retries']==0
                            and not r['flash_allowed'],'Unexpected synthetic program fault outcome')
                    cases+=1
    return dict(cases=cases,stopped=cases,automatic_retries=0,flash_allowed=False)



def qualify_bundle(bundle,archive,left,right,checked):
    """Cross-check retained same-session evidence; never authorize a write."""
    from airreps.diagnostic_bundle import inspect
    from airreps.combined_preflight import assess
    from airreps.diagnostic_readiness import ADVISORY_MIN,ADVISORY_MAX_SPREAD
    retained=inspect(bundle)
    require(retained['manifest']['complete'] is True,'Complete diagnostic bundle required')
    reports=retained['reports']
    info=reports['info.json']
    link=reports['link.json']
    preflight=assess(reports['probe.json'],info,archive,left,right)
    require(preflight['target']==checked['target'] and
            preflight['package_sha256']==checked['package_sha256'],
            'Candidate changed between laboratory and preflight')
    blockers=[]
    if preflight['offline_cross_checks_pass'] is not True:
        blockers.append('combined_preflight_cross_checks_failed')
    if len(link['cycles'])<3:
        blockers.append('fewer_than_three_link_cycles')
    if not all(c['destination_pattern_matches'] for c in link['cycles']):
        blockers.append('link_destination_pattern_changed')
    samples={}
    for role,key in (('agent','role_0_percent_samples'),('partner','partner_role_0_percent_samples')):
        values=info['battery'][key]+[c[role+'_role_0_percent'] for c in link['cycles']]
        samples[role]=dict(count=len(values),minimum=min(values),maximum=max(values),
                           spread=max(values)-min(values))
        if min(values)<ADVISORY_MIN:
            blockers.append(role+'_role_0_below_advisory_minimum')
        if max(values)-min(values)>ADVISORY_MAX_SPREAD:
            blockers.append(role+'_role_0_spread_above_advisory_maximum')
    # No identity digest, raw packets or private file names in this summary.
    return dict(scope='offline_retained_bundle_qualification',
                retained_bundle_integrity_verified=True,
                combined_preflight_cross_checks_pass=preflight['offline_cross_checks_pass'],
                target_coverage_complete=preflight['target_coverage_complete'],
                link_cycles=len(link['cycles']),role_0_sample_summary=samples,
                offline_observations_consistent=not blockers,
                observation_blockers=blockers,preflight_blockers=preflight['blockers'],
                source_authenticity_verified=False,snapshot_freshness_verified=False,
                future_link_stability_verified=False,physical_power_verified=False,
                upgrade_path_verified=False,recovery_verified=False,flash_allowed=False)


def journaled_nominal_runs(packages,hashes,snapshots,root):
    if root is not None:
        root=Path(root)
        root.mkdir(mode=0o700,exist_ok=False)
        import os
        if hasattr(os,'O_DIRECTORY'):
            fd=os.open(root.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    return [virtual_update.run(packages,hashes,snapshots,agent,commit=True,
                journal_path=root/f'agent-{agent}.jsonl' if root is not None else None)
            for agent in SIDES]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,help='Optional complete private diagnostic-bundle directory')
    p.add_argument('--journal-dir',type=Path,help='New private directory for two nominal virtual journals')
    p.add_argument('--expected-head',help='External head SHA-256 for journal inspection only')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--self-test',action='store_true',help='Run synthetic matrix without any input files')
    mode.add_argument('--source-only',action='store_true',help='Verify exact BullSuper APK evidence without firmware or backup')
    mode.add_argument('--inspect-journal',type=Path,help='Inspect a retained virtual exchange journal without resuming')
    for name in ('apk','archive','left','right'):
        p.add_argument(name,type=Path,nargs='?')
    a=p.parse_args()
    try:
        paths=(a.apk,a.archive,a.left,a.right)
        if a.inspect_journal is not None:
            require(all(x is None for x in paths) and a.bundle is None and a.journal_dir is None,
                    'Journal inspection accepts no other files')
            report=virtual_journal.inspect(a.inspect_journal,expected_head=a.expected_head)
            print(json.dumps(report,indent=2))
            return 1 if report['manual_review_required'] else 0
        require(a.expected_head is None,'Expected head is for journal inspection only')
        if a.self_test:
            require(all(x is None for x in paths) and a.bundle is None,'Self-test accepts no input files')
            retained=None
            if a.journal_dir is not None:
                from airreps.workspace_status import SECTOR
                packages={'left':b'L'*256,'right':b'R'*256}
                hashes={s:virtual_update.sha(v) for s,v in packages.items()}
                retained=journaled_nominal_runs(packages,hashes,{s:bytes(SECTOR) for s in SIDES},a.journal_dir)
                require(all(r['virtual_commit_complete'] for r in retained),'Nominal journaled self-test failed')
            print(json.dumps(dict(exercise(),storage_fault_matrix=exercise_storage_faults(),
                                  activation_fault_matrix=activation.exercise(model),
                                  activation_source_observations=activation.observations(),
                                  modern_response_observations=responses.observations(),
                                  virtual_transaction_matrix=virtual_update.exercise(),
                                  virtual_journal_matrix=virtual_journal.exercise(virtual_update.run),
                                  virtual_recovery_matrix=virtual_recovery.exercise(virtual_update.run),
                                  retained_virtual_nominal_runs=retained),indent=2))
            return 0
        if a.source_only:
            require(a.apk is not None and all(x is None for x in paths[1:]) and a.bundle is None and a.journal_dir is None,
                    'Source-only accepts exactly one APK and no bundle')
            print(json.dumps(verify_source_only(a.apk),indent=2))
            return 0
        require(all(x is not None for x in paths),'Provide APK, original archive and both firmware files')
        evidence=factory.source_check(a.apk,pins=merged_pins(),offer_sites=queues.OFFER_SITES)
        checked=check(a.left,a.right)
        require(checked['target']=='V310.6.505.153','Only .153 has the existing target backup coverage')
        qualification=None
        if a.bundle is None:
            load_original(a.archive)
        else:
            qualification=qualify_bundle(a.bundle,a.archive,a.left,a.right,checked)
        packages={}
        for side,path in zip(SIDES,(a.left,a.right)):
            with path.open('rb') as f:
                from airreps.workspace_status import LENGTH
                packages[side]=f.read(LENGTH+1)
        hashes=checked['package_sha256']
        runs=[model(packages,hashes,agent) for agent in SIDES]
        require(all(r['synthetic_transfer_complete'] for r in runs),'Nominal synthetic model failed')
        virtual_runs=journaled_nominal_runs(packages,hashes,
                      {s:bytes((255,))*len(padded_package(packages[s])) for s in SIDES},a.journal_dir)
        require(all(r['virtual_commit_complete'] for r in virtual_runs),'Virtual transaction failed')
        print(json.dumps(dict(source_check=evidence,target=checked['target'],
            virtual_transaction_matrix=virtual_update.exercise(),virtual_nominal_runs=virtual_runs,
            virtual_journal_matrix=virtual_journal.exercise(virtual_update.run),
            virtual_recovery_matrix=virtual_recovery.exercise(virtual_update.run),
            diagnostic_protocol_crosscheck=diagnostic_protocol_crosscheck(),
            storage_protocol_observations=storage_protocol_observations(),
            activation_source_observations=activation.observations(),
            framing_source_observations=framing_observations(),
            modern_control_crosscheck=modern.crosscheck(),
            modern_response_observations=responses.observations(),
            activation_fault_matrix=activation.exercise(model),
            storage_fault_matrix=exercise_storage_faults(),
            package_sha256=hashes,original_archive_integrity_checked=True,
            erased_workspace_assumed_for_nominal_runs=True,
            nominal_runs=runs,synthetic_fault_matrix=exercise(),
            retained_bundle_qualification=qualification,
            modern_update_verified=False,flash_allowed=False,blockers=list(BLOCKERS)),indent=2))
        return 1 if qualification is not None and not qualification['offline_observations_consistent'] else 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
