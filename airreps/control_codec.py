"""Legacy dual-FOTA control-frame profile from AB1562_UT 2020.

Offline only. Request payloads and expected response types come from DEX.
Minimal status-only responses below are synthetic, not captured S505 replies.
There is deliberately no transport, arbitrary parameter or activation API.
"""
import hashlib
import struct
from types import MappingProxyType

# Stage -> command ID, exact one-recipient dual-FOTA payload, response type.
# Source: forSingle stage constructors/genRacePackets, manager's dual branch,
# Converter.shortToBytes, and corresponding forTws constructors.
PROFILE=MappingProxyType({
    'fota_start': (0x1c08,b'\x01\xff',0x5d),
    'start_transaction': (0x1c0a,b'\x01\xff',0x5d),
    'unlock': (0x0430,b'\x01\xff\x00\x00',0x5d),
    'check_integrity': (0x1c01,b'\x01\xff\x00',0x5d),
    'write_state': (0x1c06,b'\x01\xff\x11\x03',0x5d),
    'stop': (0x1c03,b'\x07\x01\xff\x04',0x5d),
    'commit': (0x1c02,b'\x01\xff',0x5b),
})
FAULTS=('wrong_command','wrong_type','wrong_route','truncated','duplicate','rejected','lost')


def frame(kind,command,payload):
    return bytes((5,kind))+struct.pack('<HH',len(payload)+2,command)+payload


def wrap(inner,kind):
    return frame(kind,0x0d01,b'\x05\x07'+inner)


def request(stage,*,partner=False):
    if stage not in PROFILE or type(partner) is not bool:
        raise ValueError('Unknown offline control profile')
    command,payload,_=PROFILE[stage]
    inner=frame(0x5a,command,payload)
    return wrap(inner,0x5a) if partner else inner


def decode_request(raw,stage,*,partner=False):
    if raw!=request(stage,partner=partner):
        raise ValueError('Control request differs from legacy profile')
    return PROFILE[stage][1]


def synthetic_response(stage,*,partner=False,status=0):
    command,_,kind=PROFILE[stage]
    inner=frame(kind,command,bytes((status,)))
    # The old CommitRelay constructor expects 0x5b for both layers;
    # the other six stages expect 0x5d. ACK ordering here is NOT asserted
    # to be a device capture, and the body is deliberately synthetic.
    return wrap(inner,kind) if partner else inner


def confirmation(raw,stage,*,partner=False):
    """Strict status-only synthetic model; not a general live parser."""
    command,_,kind=PROFILE[stage]
    if not isinstance(raw,bytes):
        raise ValueError('Missing synthetic control confirmation')
    if partner:
        if len(raw)!=15 or raw[:8]!=frame(kind,0x0d01,b'\x05\x07'+b'\x00'*7)[:8]:
            raise ValueError('Control relay envelope mismatch')
        raw=raw[8:]
    if len(raw)!=7 or raw[:6]!=frame(kind,command,b'\x00')[:6]:
        raise ValueError('Control confirmation command/type/length mismatch')
    status=raw[6]
    if status:
        if stage=='commit' and status==0x15:
            raise ValueError('Legacy commit BATTERY_LOW')
        raise ValueError(f'Unaccepted control status 0x{status:02x}')
    return True


def replay_control(stage,*,partner=False,fault=None):
    if fault is not None and fault not in FAULTS and not (fault=='battery_low' and stage=='commit'):
        raise ValueError('Unknown control replay fault')
    raw=request(stage,partner=partner)
    decode_request(raw,stage,partner=partner)
    response=synthetic_response(stage,partner=not partner if fault=='wrong_route' else partner,
                                status=0x15 if fault=='battery_low' else 0xff if fault=='rejected' else 0)
    if fault=='wrong_command':
        response=response[:-3]+bytes((response[-3]^1,))+response[-2:]
    elif fault=='wrong_type':
        response=bytes((response[0],response[1]^6))+response[2:]
    elif fault=='truncated':
        response=response[:-1]
    elif fault=='duplicate':
        response+=response
    elif fault=='lost':
        response=None
    confirmation(response,stage,partner=partner)
    return dict(stage=stage,route='partner' if partner else 'agent',
                request_sha256=hashlib.sha256(raw).hexdigest(),
                request_bytes=len(raw),synthetic_response_bytes=len(response),
                legacy_request_profile=True,synthetic_confirmation_verified=True,
                live_control_verified=False,flash_allowed=False)
