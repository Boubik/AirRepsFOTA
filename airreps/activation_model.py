"""Offline activation evidence and fault model; no device command execution.

The pinned SDK constructor/parser findings describe source, not S505 state
transitions. The laboratory deliberately treats every phase confirmation as
synthetic and requires separate observations before even a hypothetical
completion classification.
"""
import hashlib
from airreps.airreps_fota import require
from airreps.bullsuper_factory import FOTA
from airreps.bullsuper_queue import queue
from airreps.fota_codec import CRC_TABLE, REVERSE, crc8
from airreps.modern_control import PROFILE_1562, fixture_evidence
from airreps import modern_response

CRC='Lcom/airoha/libutils/CRC8;->'
C=FOTA+'stage/forSingle/FotaStage_05_Commit;->'
R=FOTA+'stage/forSingle/FotaStage_05_DetachReset;->'
PINS={
 CRC+'<init>(B)V':'0298386dd3f679849b8cbb2e171b740611b0b04f72b1f2436e5568ff330def44',
 CRC+'getValue()J':'d19e3a22c6eea82b66ed19323d5ac8f36a0c736b50ae0abf5a3a96ab96aab1b4',
 CRC+'update([B)V':'84ef41abef9de9ed1857fd47ef637089708f92017b9bac3a765e329754ad3c9f',
 CRC+'update([BII)V':'5c4b87e42fa8795eb52d4f80638324a61fb11aceb56570dbc95b0c3da7e34f26',
 C+'genRacePackets()V':'0c6d6b1b021938803d2e2757bb32427dc28c3788c824bab01749f4aec5e2c1d1',
 C+'isErrorOccurred()Z':'efe4faeb9be6573d67edc94df656f750a506fb44c9d16d4a84c5a5f2e7a54ff5',
 C+'parsePayloadAndCheckCompeted(I[BBI)Lcom/airoha/libbase/RaceCommand/packet/PacketStatusEnum;':'37ffa3366c2640bb4d739163f6f404825dd558f04f6b30f587a6953892315d01',
 R+'genRacePackets()V':'bd132cbd575ca4a86fe35cc1e90ef791cf5849a72da119bacaf88ad3ff53e76b',
 FOTA+'AirohaFotaMgrEx1562;->notifyCommitComplete()V':'2e8e301d53a13f72ed6c9c10510c2a9cb9d0cbb645461952410d253d5c06eada',
}
TABLE_HASH='f70e2cc6c72bf6dbca825180cdec51761f0cc624ed35a5525f6398c6893a6f4c'
NIBBLE_HASH='a7becd43c1de3b2e78f02487af261536ef05e65091673703ae6bc720345ccf2d'
SIDES=('left','right')
FAULTS=('lost','rejected','wrong_route','duplicate','disconnect')


def crc_observations():
    """Compare our tables with digests independently extracted from the APK.

    The inspected SDK reflects at the end of update(), not getValue().
    Equivalence is for a single update from zero, not incremental calls.
    """
    require(hashlib.sha256(bytes(CRC_TABLE)).hexdigest()==TABLE_HASH,
            'Legacy CRC table differs from pinned SDK table')
    nibble=tuple(REVERSE[x]>>4 for x in range(16))
    require(hashlib.sha256(bytes(nibble)).hexdigest()==NIBBLE_HASH,
            'Legacy reflection table differs from pinned SDK table')
    def sdk_one_shot(data):
        value=0
        for byte in data:
            value=CRC_TABLE[value^byte]
        return (nibble[value&15]<<4)|nibble[value>>4]
    vectors=[bytes((n,)) for n in range(256)]
    vectors.extend((b'',bytes(range(256)),b'\xff'*256,b'\x00'*256,b'123456789'))
    require(all(crc8(v)==sdk_one_shot(v) for v in vectors),'CRC one-shot mismatch')
    return dict(scope='static_sdk_crc_corroboration',table_entries=256,reflection_entries=16,
                table_sha256=TABLE_HASH,reflection_sha256=NIBBLE_HASH,
                one_shot_vectors=len(vectors),one_shot_equivalence=True,
                incremental_equivalence_verified=False,live_program_verified=False,flash_allowed=False)


def observations():
    return dict(scope='static_bullsuper_activation_observations',
                source_method_pins=len(PINS),crc=crc_observations(),
                commit_stage_success_statuses=['0x00','0xd0','0xd1'],
                commit_stage_battery_low_status='0x15',
                commit_error_timer_argument_ms=15000,
                completion_callback_checks_installed_version=False,
                detach_reset_has_distinct_stage=True,
                actual_commit_effect_verified=False,actual_reset_effect_verified=False,
                independent_recovery_verified=False,flash_allowed=False)


def phase_model(transfer,*,phase,fault_at=None,fault=None,prior_commit=None):
    """Synthetic phase prefix only. No inferred path from commit to reset."""
    require(phase in ('commit','reset'),'Invalid hypothetical activation phase')
    require(transfer.get('scope')=='offline_ex1562_nominal_transfer_with_legacy_memory_replay'
            and transfer.get('flash_allowed') is False and transfer.get('agent') in SIDES,
            'Expected synthetic transfer report')
    agent=transfer['agent']
    rows=queue(phase,agent)
    require((fault is None and fault_at is None) or
            (fault in FAULTS and type(fault_at) is int and 1<=fault_at<=len(rows)),
            'Invalid synthetic phase fault')
    prerequisites=(transfer.get('synthetic_transfer_complete') is True and
                   transfer.get('failed_stage') is None and
                   transfer.get('synthetic_integrity_sides')==list(SIDES) and
                   transfer.get('synthetic_marker_sides')==list(SIDES) and
                   transfer.get('hypothetical_needs_filesystem') is False)
    if phase=='reset':
        # A hypothetical complete commit is necessary in THIS test harness,
        # not proof that BullSuper always calls reset after commit.
        prerequisites=prerequisites and prior_commit==phase_model(transfer,phase='commit')
    prefix=[]
    pending=None
    if prerequisites:
        for row in rows:
            if row['index']==fault_at:
                pending=dict(row,synthetic_fault=fault)
                break
            entry=dict(row,synthetic_placeholder_only=True)
            if row['stage'] in PROFILE_1562:
                partner=row['role']=='partner'
                entry['offline_request_fixture']=fixture_evidence(row['stage'],partner=partner)
                if row['stage'] in modern_response.SUPPORTED:
                    entry['synthetic_response_fixture']=modern_response.confirm(
                        modern_response.synthetic_reply(row['stage'],partner=partner),row['stage'],partner=partner)
            prefix.append(entry)
    effects=[r['side'] for r in prefix+([pending] if pending else [])
             if r['stage'] in ('commit','detach_reset')]
    return dict(scope='hypothetical_activation_phase_prefix',phase=phase,agent=agent,
                package_sha256=transfer.get('package_sha256'),prerequisites_met=bool(prerequisites),
                completed_placeholders=prefix,interrupted_stage=pending,
                synthetic_phase_complete=bool(prerequisites and len(prefix)==len(rows)),
                possible_effect_sides=sorted(set(effects)),
                actual_effects_unresolved=bool(effects),
                device_acknowledgements_verified=False,post_reset_version_verified=False,
                automatic_retries=0,recovery_verified=False,flash_allowed=False)


def exercise(model):
    packages={'left':b'A'*4096,'right':b'B'*4096}
    hashes={s:hashlib.sha256(v).hexdigest() for s,v in packages.items()}
    cases=0
    for agent in SIDES:
        t=model(packages,hashes,agent)
        commit=phase_model(t,phase='commit')
        require(commit['synthetic_phase_complete'],'Nominal synthetic commit failed')
        for phase in ('commit','reset'):
            prior=commit if phase=='reset' else None
            nominal=phase_model(t,phase=phase,prior_commit=prior)
            require(nominal['synthetic_phase_complete'] and not nominal['flash_allowed'],
                    'Nominal synthetic phase failed')
            for at in range(1,7):
                for fault in FAULTS:
                    r=phase_model(t,phase=phase,fault_at=at,fault=fault,prior_commit=prior)
                    require(not r['synthetic_phase_complete'] and len(r['completed_placeholders'])==at-1
                            and r['interrupted_stage']['index']==at and r['automatic_retries']==0
                            and not r['flash_allowed'],'Synthetic activation interruption mismatch')
                    if phase=='commit':
                        blocked=phase_model(t,phase='reset',prior_commit=r)
                        require(not blocked['prerequisites_met'] and not blocked['completed_placeholders'],
                                'Incomplete synthetic commit must block later phase')
                    cases+=1
    return dict(interruption_cases=cases,stopped=cases,automatic_retries=0,
                actual_activation_verified=False,recovery_verified=False,flash_allowed=False)
