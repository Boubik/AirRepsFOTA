"""Conservative offline workspace comparison; not a live updater.

Inspired by the legacy SDK comparison stage, not an exact reproduction of
its range-selection/skip policy. No hardware transport or command dispatch.
"""
import hashlib
import struct
from airreps.airreps_fota import require
from airreps.fota_codec import PAGE, BLANK, padded_package
from airreps.workspace_status import START, LENGTH, SECTOR

ERASED = b'\xff' * SECTOR


def sha(data):
    return hashlib.sha256(data).digest()


def validate_range(address, length):
    require(type(address) is int and type(length) is int and
            length > 0 and address >= START and address+length <= START+LENGTH and
            address % SECTOR == length % SECTOR == 0, 'Range outside aligned workspace')


def decode_hash_response(frame, address, length):
    """Conservative synthetic profile derived from legacy parser offsets.

    Byte 7 is assumed to be count=1; not independently verified on S505.
    Do not use this function as proof of live workspace contents.
    """
    validate_range(address,length)
    require(isinstance(frame,bytes) and len(frame)==50 and
            frame[:6]==bytes.fromhex('055d2e003104'), 'Invalid hash response header or length')
    require(frame[6:10]==bytes((0,1,255,0)), 'Unexpected hash response status/count/recipient/storage')
    require(struct.unpack_from('<II',frame,10)==(address,length), 'Hash response range mismatch')
    return frame[18:50]


def compare(package, workspace):
    """Compare a *known, simulated* workspace prefix to a padded package.

    None denotes unknown contents; any incomplete byte snapshot is rejected.
    No assumption about live erased bits, role binding or snapshot freshness.
    """
    target=padded_package(package)
    require(workspace is None or isinstance(workspace,bytes) and len(workspace)==len(target),
            'Expected exact padded workspace prefix or None')
    counts=dict(identical_sectors=0,blank_sectors=0,dirty_sectors=0,unknown_sectors=0,
                modeled_erase_sectors=0,modeled_program_pages=0,skipped_program_pages=0)
    memory=bytearray(workspace) if workspace is not None else None
    for i in range(0,len(target),SECTOR):
        desired=target[i:i+SECTOR]
        pages=sum(desired[j:j+PAGE]!=BLANK for j in range(0,SECTOR,PAGE))
        old=workspace[i:i+SECTOR] if workspace is not None else None
        if old is None:
            counts['unknown_sectors']+=1
            continue
        if sha(old)==sha(desired):
            require(old==desired,'Unexpected digest collision')
            counts['identical_sectors']+=1
            counts['skipped_program_pages']+=pages
            continue
        if old==ERASED:
            counts['blank_sectors']+=1
        else:
            counts['dirty_sectors']+=1
            counts['modeled_erase_sectors']+=1
            memory[i:i+SECTOR]=ERASED
        for j in range(0,SECTOR,PAGE):
            data=desired[j:j+PAGE]
            if data==BLANK:
                continue
            require(memory[i+j:i+j+PAGE]==BLANK,'Simulated page not erased')
            memory[i+j:i+j+PAGE]=data
            counts['modeled_program_pages']+=1
    verified=memory is not None
    if verified:
        require(bytes(memory)==target,'Workspace model readback mismatch')
    return dict(sectors=len(target)//SECTOR,**counts,
                model_resolved=verified, simulated_readback_verified=verified,
                reconstructed_package_sha256=sha(memory[:len(package)]).hex() if verified else None,
                actual_workspace_verified=False,resume_verified=False,flash_allowed=False)


def synthetic_snapshots(package):
    """Four known synthetic inputs and one intentionally unknown input."""
    target=padded_package(package)
    half=(len(target)//SECTOR//2)*SECTOR
    # Non-erased incorrect content in every sector. No real device data.
    dirty=bytes(x^1 for x in target)
    return dict(unknown=None, erased=b'\xff'*len(target),
                matching_prefix=target[:half]+b'\xff'*(len(target)-half),
                identical=target, dirty=dirty)


def scenarios(package):
    return {name:compare(package,current) for name,current in synthetic_snapshots(package).items()}
