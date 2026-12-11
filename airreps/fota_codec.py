"""Offline reproduction of legacy AB1562_UT page serialization.

No BLE imports, command dispatch, flash access, or activation. A successful
round trip is not evidence that the modern S505 accepts program commands.
"""
import hashlib
import struct
from airreps.airreps_fota import require
from airreps.workspace_status import START, LENGTH, SECTOR

PAGE = 256
BLANK = b'\xff' * PAGE


def _table_entry(value):
    for _ in range(8):
        value = ((value << 1) ^ (0x31 if value & 0x80 else 0)) & 255
    return value


CRC_TABLE = tuple(_table_entry(i) for i in range(256))
REVERSE = tuple(int(f'{i:08b}'[::-1], 2) for i in range(256))


def crc8(data):
    """Legacy CRC8(0), update(byte[]), getValue(): reflect final accumulator."""
    value = 0
    for byte in data:
        value = CRC_TABLE[value ^ byte]
    return REVERSE[value]


def _check_address(address):
    require(type(address) is int and START <= address <= START+LENGTH-PAGE
            and address % PAGE == 0, 'Page outside aligned candidate workspace')


def encode_page(address, data, *, partner=False):
    _check_address(address)
    require(isinstance(data, bytes) and len(data) == PAGE, 'Expected 256-byte page')
    payload = bytes((0, 1, crc8(data))) + struct.pack('<I', address) + data
    inner = b'\x05\x5a' + struct.pack('<H', len(payload)+2) + b'\x02\x04' + payload
    if partner:
        return b'\x05\x5a' + struct.pack('<H', len(inner)+4) + b'\x01\x0d\x05\x07' + inner
    return inner


def decode_page(frame, *, partner=False):
    require(isinstance(frame, bytes), 'Expected bytes')
    if partner:
        require(len(frame)==277 and frame[:2]==b'\x05\x5a'
                and int.from_bytes(frame[2:4],'little')==len(frame)-4
                and frame[4:8]==b'\x01\x0d\x05\x07', 'Invalid relay frame')
        frame=frame[8:]
    require(len(frame)==269 and frame[:2]==b'\x05\x5a'
            and int.from_bytes(frame[2:4],'little')==len(frame)-4
            and frame[4:8]==b'\x02\x04\x00\x01', 'Invalid page frame')
    address=int.from_bytes(frame[9:13],'little')
    _check_address(address)
    data=frame[13:]
    require(frame[8]==crc8(data), 'Page CRC mismatch')
    return address,data


def padded_package(package):
    require(isinstance(package,bytes) and 0<len(package)<=LENGTH, 'Package outside workspace capacity')
    data=package+b'\xff'*(-len(package)%SECTOR)
    require(len(data)<=LENGTH,'Padded package exceeds workspace')
    return data


def roundtrip(package, *, partner=False):
    """Model every sector as erased. Never skip nonblank data by assumption."""
    padded=padded_package(package)
    memory=bytearray(b'\xff'*len(padded))
    seen=set()
    stream=hashlib.sha256()
    count=wire=skipped=0
    for start in range(0,len(padded),SECTOR):
        # SDK builds a stack of nonblank pages for each differing sector.
        for offset in range(start+SECTOR-PAGE,start-1,-PAGE):
            page=padded[offset:offset+PAGE]
            if page==BLANK:
                skipped+=1
                continue
            frame=encode_page(START+offset,page,partner=partner)
            address,decoded=decode_page(frame,partner=partner)
            require(address==START+offset and address not in seen, 'Unexpected or duplicate simulated page')
            seen.add(address)
            require(memory[offset:offset+PAGE]==BLANK, 'Simulated page was not erased')
            memory[offset:offset+PAGE]=decoded
            stream.update(frame)
            count+=1
            wire+=len(frame)
    require(bytes(memory)==padded, 'Simulated reconstruction differs')
    return dict(route='partner' if partner else 'agent', pages_serialized=count,
                blank_pages_omitted=skipped, padded_bytes=len(padded), request_bytes=wire,
                request_stream_sha256=stream.hexdigest(),
                reconstructed_package_sha256=hashlib.sha256(memory[:len(package)]).hexdigest(),
                roundtrip_verified=True, assumed_erased_workspace=True,
                live_program_verified=False, flash_allowed=False)
