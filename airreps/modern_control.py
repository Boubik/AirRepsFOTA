"""AB1562 BullSuper control request codec, offline only.

Transcribes the inspected firmware (not filesystem) queue constructors.
The one-record FF / storage-0 case is an explicit fixture assumption, not
an inference from the two-record diagnostic response or device readiness.
Do not send these bytes. No transport or modern response parser.
"""
import hashlib
import struct
from types import MappingProxyType

from airreps.airreps_fota import require
from airreps.bullsuper_factory import FOTA
from airreps.control_codec import PROFILE,frame,wrap,request as legacy_request
from airreps.outbound_policy import validate

S=FOTA+'stage/forSingle/'
T=FOTA+'stage/forTws/'
M=FOTA+'Airoha1562FotaMgr;'
ARG='(Lcom/airoha/libfota1562/Airoha1562FotaMgr;'
PINS={
 S+'FotaStage_00_FotaStart;->genRacePackets()V':'c1598a78e0c490d57012734951c86ee5b3a6f00b8e2e3512a183b979f320c1fe',
 S+'FotaStage_01_StartTranscation;->genRacePackets()V':'da182aed489fcc5ce581a75cddec15c407ea6e6c3bcbbcb0854cc26ab70d852e',
 S+'FotaStage_01_Lock_Unlock;->createRacePacket()Lcom/airoha/libbase/RaceCommand/packet/RacePacket;':'b12e286f050c54f8b3d843e5dad9a2dd7b58c51f85de49160d6ee08a7bd4ee0f',
 S+'FotaStage_WriteState;->genRacePackets()V':'2b4f7a14cc05bf588f532461a144316875ad14551f5740833022b7961bd8c062',
 M+'->createQueryFotaPartitionInfo()[Lcom/airoha/libfota1562/stage/forTws/QueryPartitionInfo;':'c9b36eefd5df2c9b58cf8dd4da388531a09d784d3b56ddc64392d460a69c413f',
 S+'FotaStage_00_FotaStart;-><init>'+ARG+'[B)V':'23357c9595d85ed0a0d0b49df20d8d26c043d259c498b8fd2248c0b9872abdc4',
 S+'FotaStage_01_StartTranscation;-><init>'+ARG+')V':'d70dd3e9b8a209e6f1318d61c0b67afd4cca3508a7d30bc738f9ed1e80ae1340',
 S+'FotaStage_01_Lock_Unlock;-><init>'+ARG+'Z)V':'f922e7f33b45927aed6bcc78578c2e404439be6189fcb05840d692fd22720317',
 S+'FotaStage_WriteState;-><init>'+ARG+'I)V':'9d5c124abb3b770890467e00dc06e5dc2929dc1e55250d9c2ef7199fe6cc99e0',
 S+'FotaStage_05_Commit;-><init>'+ARG+')V':'a0e99b20fefe3fc9ea6d927fa79cd931285753854538862fd019228c8b11d7df',
 S+'FotaStage_05_DetachReset;-><init>'+ARG+')V':'f10e230479325e0b8b72fc5ccbbdf5c25d3e823e7afea46d74e1aed0ca75a3ca',
 T+'FotaStage_00_FotaStartRelay;-><init>'+ARG+'[B)V':'34ef3a6e0b0357185384311bedb10f51785f413079b1bc7dd54742b4fc37277a',
 T+'FotaStage_01_StartTranscationRelay;-><init>'+ARG+')V':'01156d4086636a9149a6cd90bf0a2aa8a038d5d660dba92164d5a151d90d5b1c',
 T+'FotaStage_01_Lock_UnlockRelay;-><init>'+ARG+'Z)V':'99ccff4c06a562b4a8520f67811d503b7ddf21b385cfdea546db44a48ccb8685',
 T+'FotaStage_WriteStateRelay;-><init>'+ARG+'I)V':'70d0ed5c4084bd11cd540f4a7fb95f5651f3978ca91ebb6c12aab7429b38fd67',
 T+'FotaStage_05_CommitRelay;-><init>'+ARG+')V':'4f2c63d44aeb64db035c7b3a686f4f8c2a9ad95b712bdfedba7b390a7b66123e',
 T+'FotaStage_05_DetachResetRelay;-><init>'+ARG+')V':'d6f8fc6ec2f2d3c1d32444b2d55c1ab36e336f866f66e4ee5cef4f0234db1d69',
}
# Specific nominal dual firmware queue, one hypothetical FF/storage-0 record.
# Commit/reset remain separately modeled; reset carries no recipient payload.
PROFILE_1562=MappingProxyType({
 'fota_start':(0x1c08,bytes.fromhex('01ff'),0x5d),
 'start_transaction':(0x1c0a,bytes.fromhex('01ff'),0x5d),
 'unlock':(0x0430,bytes.fromhex('01ff0000'),0x5d),
 'check_integrity':(0x1c01,bytes.fromhex('01ff00'),0x5d),
 'write_state':(0x1c06,bytes.fromhex('01ff1103'),0x5d),
 'commit':(0x1c02,bytes.fromhex('01ff'),0x5b),
 'detach_reset':(0x1c05,b'',None),
})


def encode(stage,*,partner=False):
    require(stage in PROFILE_1562 and type(partner) is bool,'Unknown offline modern control fixture')
    cid,payload,_=PROFILE_1562[stage]
    inner=frame(0x5a,cid,payload)
    return wrap(inner,0x5a) if partner else inner


def decode(raw,stage,*,partner=False):
    require(type(raw) is bytes and raw==encode(stage,partner=partner),
            'Modern control fixture mismatch')
    return PROFILE_1562[stage][1]


def fixture_evidence(stage,*,partner=False):
    """Generate and validate a fixture without returning a sendable frame."""
    raw=encode(stage,partner=partner)
    require(decode(raw,stage,partner=partner)==PROFILE_1562[stage][1],
            'Control fixture decode mismatch')
    try:
        validate(raw)
    except ValueError:
        pass
    else:
        raise ValueError('Mutating control fixture accepted by read-only policy')
    return dict(request_sha256=hashlib.sha256(raw).hexdigest(),request_bytes=len(raw),
                hypothetical_one_record_profile=True,outbound_policy_rejects=True,
                transmitted=False,live_response_verified=False)


def crosscheck():
    rows=[]
    for stage,(cid,payload,kind) in PROFILE_1562.items():
        for partner in (False,True):
            raw=encode(stage,partner=partner)
            require(decode(raw,stage,partner=partner)==payload,'Control fixture decode mismatch')
            try:
                validate(raw)
            except ValueError:
                pass
            else:
                raise ValueError('Mutating control fixture accepted by read-only policy')
            shared=stage in PROFILE
            match=raw==legacy_request(stage,partner=partner) if shared else None
            require(not shared or match,'Legacy fixture differs')
            rows.append(dict(stage=stage,role='partner' if partner else 'agent',
                             command_id=f'0x{cid:04x}',request_sha256=hashlib.sha256(raw).hexdigest(),
                             request_bytes=len(raw),legacy_request_matches=match,
                             constructor_response_type=f'0x{kind:02x}' if kind is not None else None,
                             outbound_policy_rejects=True))
    return dict(scope='offline_one_record_dual_firmware_control_codec',
                hypothetical_recipient=255,hypothetical_storage_type=0,
                source_method_pins=len(PINS),profiles=rows,
                matched_legacy_requests=sum(r['legacy_request_matches'] is True for r in rows),
                firmware_partition_query_record_count=1,
                other_agent_write_state_branch_observed=True,
                selected_partition_record_verified_on_device=False,
                reset_response_profile_verified=False,
                response_body_and_ack_order_verified=False,
                modern_live_update_verified=False,recovery_verified=False,flash_allowed=False)
