"""Offline confirmation replay. Synthetic replies, no hardware transport.

The legacy write-stage parser uses count at offset 8 and addresses from 9.
Byte 7 is not interpreted by that parser; zero is a conservative model
constraint, not a verified S505 response contract. Never use this replay as
evidence of actual device-side programming or readiness.
"""
import hashlib
import struct
from airreps.airreps_fota import require
from airreps.fota_codec import PAGE, BLANK, encode_page, decode_page, padded_package
from airreps.workspace_status import START, SECTOR
from airreps import modern_response

RELAY_ACK = bytes.fromhex('055b0300010d00')
FAULTS = ('lost_before_apply','lost_after_apply','wrong_address','duplicate_reply',
          'wrong_route','legacy_d1','rejected','corrupted_request','wrong_readback')


def confirmation(frames, expected_address, *, partner=False):
    """Accept only the exact conservative single-page synthetic reply profile."""
    require(isinstance(frames,(tuple,list)), 'Expected complete response frames')
    if partner:
        require(len(frames)==2 and frames[0]==RELAY_ACK, 'Missing or invalid relay acknowledgement')
        frame=frames[1]
        require(len(frame)==21 and frame[:2]==b'\x05\x5d' and
                frame[4:8]==b'\x01\x0d\x05\x07' and
                int.from_bytes(frame[2:4],'little')==len(frame)-4, 'Invalid relay response envelope')
        frame=frame[8:]
    else:
        require(len(frames)==1, 'Missing or duplicate program response')
        frame=frames[0]
    require(len(frame)==13 and frame[:2]==b'\x05\x5b' and
            frame[4:6]==b'\x02\x04' and
            int.from_bytes(frame[2:4],'little')==len(frame)-4, 'Invalid program response frame')
    require(frame[6]==0, f'Unaccepted program status 0x{frame[6]:02x}')
    require(frame[7:9]==b'\x00\x01', 'Unexpected response field or page count')
    require(int.from_bytes(frame[9:13],'little')==expected_address, 'Program response address mismatch')
    return True


def synthetic_reply(address, *, partner=False, status=0):
    """Build a model response, NOT a captured device response."""
    inner=b'\x05\x5b\x09\x00\x02\x04'+bytes((status,0,1))+struct.pack('<I',address)
    if partner:
        return [RELAY_ACK,b'\x05\x5d\x11\x00\x01\x0d\x05\x07'+inner]
    return [inner]


def replay(package, *, partner=False, fault=None, fault_at=None, prepared_workspace=None):
    """Offline replay on erased or exactly matching synthetic sectors.

    None retains the original fully erased simulation. An explicit prepared
    snapshot must contain only whole matching or erased sectors; no implicit
    erasure, live data collection, or automatic resume is performed.
    """
    padded=padded_package(package)
    require(fault is None or fault in FAULTS,'Unknown replay fault')
    erased=b'\xff'*SECTOR
    initial=b'\xff'*len(padded) if prepared_workspace is None else prepared_workspace
    require(isinstance(initial,bytes) and len(initial)==len(padded), 'Invalid prepared workspace size')
    require(all(initial[i:i+SECTOR] in (erased,padded[i:i+SECTOR])
                for i in range(0,len(padded),SECTOR)), 'Prepared workspace contains dirty sectors')
    pages=[offset for start in range(0,len(padded),SECTOR)
           if initial[start:start+SECTOR]!=padded[start:start+SECTOR]
           for offset in range(start+SECTOR-PAGE,start-1,-PAGE)
           if padded[offset:offset+PAGE]!=BLANK]
    require((fault is None and fault_at is None) or
            (fault=='wrong_readback' and fault_at is None) or
            (fault not in (None,'wrong_readback') and type(fault_at) is int and 1<=fault_at<=len(pages)),
            'Invalid fault location')
    memory=bytearray(initial)
    confirmed=sent=0
    ack_bytes=0
    def result(error=None, ambiguous=False, readback=False):
        return dict(route='partner' if partner else 'agent', expected_pages=len(pages),
                    requests_attempted=sent, confirmed_pages=confirmed,
                    synthetic_response_bytes=ack_bytes, replay_complete=error is None,
                    error=error, ambiguous_page=ambiguous, automatic_retries=0,
                    simulated_readback_verified=readback, actual_device_verified=False,
                    resume_verified=False, flash_allowed=False)
    for i,offset in enumerate(pages,1):
        address=START+offset
        current=fault if i==fault_at else None
        frame=encode_page(address,padded[offset:offset+PAGE],partner=partner)
        sent+=1
        if current=='lost_before_apply':
            return result('No program confirmation',True)
        if current=='corrupted_request':
            frame=frame[:-1]+bytes((frame[-1]^1,))
        try:
            decoded_address,data=decode_page(frame,partner=partner)
            require(decoded_address==address and memory[offset:offset+PAGE]==BLANK,
                    'Invalid simulated destination')
        except ValueError as exc:
            return result(str(exc),True)
        # Device-model state may change before the host receives a response.
        memory[offset:offset+PAGE]=data
        if current=='lost_after_apply':
            return result('No program confirmation',True)
        responses=synthetic_reply(address if current!='wrong_address' else address+PAGE,
                                  partner=not partner if current=='wrong_route' else partner,
                                  status=0xd1 if current=='legacy_d1' else 0xff if current=='rejected' else 0)
        if current=='duplicate_reply':
            responses.append(responses[-1])
        ack_bytes+=sum(map(len,responses))
        try:
            confirmation(responses,address,partner=partner)
            modern_response.confirm(responses,'program',partner=partner,address=address)
        except ValueError as exc:
            return result(str(exc),True)
        confirmed+=1
    if fault=='wrong_readback':
        memory[0]^=1
    if bytes(memory)!=padded:
        return result('Final simulated readback mismatch',False)
    require(confirmed==len(pages),'Missing simulated confirmation')
    report=result(readback=True)
    report['reconstructed_package_sha256']=hashlib.sha256(memory[:len(package)]).hexdigest()
    return report
