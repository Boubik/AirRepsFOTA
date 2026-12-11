"""Offline AB1562 erase request and response-fixture validation.

Source observations concern the supplied BullSuper SDK, NOT S505 response
captures. Exact lengths, zero reserved bytes and relay ACK ordering below
are conservative synthetic fixture constraints. No transport or live writes.
"""
import hashlib
import struct
from airreps.airreps_fota import require
from airreps.bullsuper_factory import FOTA
from airreps.control_codec import frame,wrap
from airreps.modern_control import PROFILE_1562
from airreps.outbound_policy import validate
from airreps.workspace_status import START,LENGTH,SECTOR
from airreps.fota_codec import PAGE

E=FOTA+'stage/forSingle/FotaStage_11_EraseFlashPartition;->'
R='Lcom/airoha/libbase/relay/RelayRespExtracter;->'
M='(Lcom/airoha/libfota1562/Airoha1562FotaMgr;)V'
STATUS='Lcom/airoha/libbase/RaceCommand/packet/PacketStatusEnum;'
PINS={
 E+'<init>'+M:'7735014c38b9c81719893dfea060657d34f3c3876ec91ddf1d65083ad0acb4df',
 E+'genRacePackets()V':'fca97760abb3489890be943682a73fb405e38b00bddea09d0c97c4407517c3ef',
 E+'parsePayloadAndCheckCompeted(I[BBI)'+STATUS:'6991d9b67552a02a16a6bd015736a5b93eb555c38c31cdbf101c8aeb9286f8f1',
 E+'isCompleted()Z':'c72f1cd105ca8aa7dc4dd8a3ef5ba8207209cfec15f15802516d744ea3d390b9',
 FOTA+'stage/forTws/FotaStage_21_EraseFlashPartitionRelay;-><init>'+M:'0afb675f12921568e817498edb891387407f2d15844ab7892588f8dee16f56ac',
 FOTA+'stage/FotaStage;->handleResp(I[BI)B':'88e8afb858701724c042e3f6abd82449899815f769304b35f3d9932082745606',
 R+'extractRelayRespPacket([B)[B':'4d5bf1f70247cdad8d3759a15ebf268e790350d8d2d49b8390d8c05ae40fc377',
 R+'extractRaceId([B)I':'7ec29f3103f9f3e67d701321b7be3c79a392de0cc167db4dc1455200ce075c3f',
 R+'extractRaceType([B)B':'93a8b59e2d6b8fe1a2b11117f85951ffec460719d3c977ef1a8354a0bd35cc5f',
 R+'extractStatus([B)B':'6f59a7c6a1dd941b09d3208d5eff2b7ae54c1fecf424d33ae7c72d1dd591d9c8',
 'Lcom/airoha/libutils/Converter;->intToByteArray(I)[B':'8d91c502329837ab97dff9068b6ea055396df4d938efc0c42f9703747a6cc5c1',
}
ACK=bytes.fromhex('055b0300010d00')
SUPPORTED=tuple(s for s in PROFILE_1562 if s!='detach_reset')+('erase','program')
SDK_SUCCESS=(0,0xd0,0xd1)


def check_address(address,unit):
    require(type(address) is int and START<=address<=START+LENGTH-unit
            and address%unit==0,'Address outside aligned synthetic workspace')


def erase_request(address,*,partner=False):
    """One synthetic sector, one assumed FF/storage-0 recipient."""
    check_address(address,SECTOR)
    require(type(partner) is bool,'Invalid role')
    inner=frame(0x5a,0x0404,struct.pack('<BBBII',1,255,0,address,SECTOR))
    return wrap(inner,0x5a) if partner else inner


def erase_fixture_evidence(address,*,partner=False):
    raw=erase_request(address,partner=partner)
    try:
        validate(raw)
    except ValueError:
        pass
    else:
        raise ValueError('Erase fixture passed read-only policy')
    return dict(request_sha256=hashlib.sha256(raw).hexdigest(),request_bytes=len(raw),
                hypothetical_single_sector=True,transmitted=False,outbound_policy_rejects=True)


def profile(stage,address):
    require(stage in SUPPORTED,'No modeled response profile for stage')
    if stage=='erase':
        check_address(address,SECTOR)
        return 0x0404,0x5d,14
    if stage=='program':
        check_address(address,PAGE)
        return 0x0402,0x5b,13
    require(address is None,'Unexpected address for control stage')
    cid,_,kind=PROFILE_1562[stage]
    return cid,kind,7


def synthetic_reply(stage,*,partner=False,address=None,status=0):
    cid,kind,_=profile(stage,address)
    require(type(partner) is bool and type(status) is int and 0<=status<=255,'Invalid fixture fields')
    body=bytes((status,))
    if stage=='erase':
        body+=bytes(3)+struct.pack('<I',address)
    elif stage=='program':
        body+=bytes((0,1))+struct.pack('<I',address)
    inner=frame(kind,cid,body)
    if partner:
        # The inspected CommitRelay constructor expects outer 5b; other
        # modeled relay stages expect 5d. ACK first is a project hypothesis.
        return (ACK,wrap(inner,0x5b if stage=='commit' else 0x5d))
    return (inner,)


def inspect_reply(frames,stage,*,partner=False,address=None):
    """Decode one exact synthetic response exchange; no device acceptance."""
    cid,kind,size=profile(stage,address)
    require(type(partner) is bool and isinstance(frames,(tuple,list)) and
            len(frames)==(2 if partner else 1) and all(type(x) is bytes for x in frames),
            'Missing, extra or malformed fixture frames')
    raw=frames[-1]
    if partner:
        require(frames[0]==ACK,'Missing or rejected synthetic relay ACK')
        require(len(raw)==size+8 and raw[:8]==frame(
            0x5b if stage=='commit' else 0x5d,0x0d01,bytes.fromhex('0507')+bytes(size))[:8],
            'Synthetic relay envelope mismatch')
        raw=raw[8:]
    require(len(raw)==size and raw[:6]==frame(kind,cid,bytes(size-6))[:6],
            'Synthetic response header or length mismatch')
    if stage=='erase':
        require(raw[7:10]==bytes(3),'Unmodeled erase response fields')
        require(int.from_bytes(raw[10:14],'little')==address,'Erase response address mismatch')
    elif stage=='program':
        require(raw[7:9]==bytes((0,1)),'Unmodeled program field or page count')
        require(int.from_bytes(raw[9:13],'little')==address,'Program response address mismatch')
    status=raw[6]
    return dict(stage=stage,role='partner' if partner else 'agent',status=status,
                sdk_status_class='success' if status in SDK_SUCCESS else
                    'battery_low' if stage=='commit' and status==0x15 else 'error',
                synthetic_zero_status_confirmed=status==0,
                nonzero_status_requires_review=status!=0,
                device_effect_verified=False,response_profile_verified_on_device=False,
                automatic_retry_allowed=False,flash_allowed=False)


def confirm(frames,stage,*,partner=False,address=None):
    result=inspect_reply(frames,stage,partner=partner,address=address)
    require(result['synthetic_zero_status_confirmed'],'Nonzero synthetic response status')
    return result


def exercise():
    checked=accepted=0
    for stage in SUPPORTED:
        address=START if stage in ('erase','program') else None
        for partner in (False,True):
            for status in range(256):
                result=inspect_reply(synthetic_reply(stage,partner=partner,address=address,status=status),
                                     stage,partner=partner,address=address)
                require(result['synthetic_zero_status_confirmed']==(status==0),'Status classification mismatch')
                accepted+=result['synthetic_zero_status_confirmed']
                checked+=1
    return dict(synthetic_status_cases=checked,zero_status_cases=accepted,
                nonzero_status_cases=checked-accepted,actual_device_verified=False,flash_allowed=False)


def observations():
    return dict(scope='offline_bullsuper_response_fixture_evidence',source_method_pins=len(PINS),
                erase_request_fields=['record_count','recipient','storage','address_le32','length_le32'],
                erase_response_address_offset=10,program_response_count_offset=8,
                program_response_address_offset=9,relay_inner_offset=8,
                sdk_success_statuses=[0,208,209],reset_response_modeled=False,
                exact_response_lengths_and_ack_order_verified_on_device=False,
                synthetic_matrix=exercise(),flash_allowed=False)
