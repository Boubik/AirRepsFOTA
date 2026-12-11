"""Synthetic erase-stage interruption model, without any wire or BLE API.

The simulator can know whether an erase took effect; the host cannot infer
that from missing confirmation. Reports deliberately expose identical host
evidence for loss before, during, or after a modeled sector change.
"""
import hashlib

from airreps.airreps_fota import require
from airreps.fota_codec import padded_package
from airreps.workspace_compare import ERASED
from airreps.workspace_status import SECTOR

FAULTS=('lost_before_apply','power_loss_during_erase','lost_after_apply','readback_mismatch')


def prepare(package, snapshot, *, fault=None, fault_at=None):
    """Return (prepared synthetic bytes or None, host-visible report).

    Only whole dirty mismatching sectors are candidates. An injected fault
    leaves the current sector ambiguous and withholds all prepared bytes.
    There is no retry, persistence, resume or device operation.
    """
    target=padded_package(package)
    require(isinstance(snapshot,bytes) and len(snapshot)==len(target),
            'Exact known synthetic snapshot required')
    dirty=[i for i in range(0,len(target),SECTOR)
           if snapshot[i:i+SECTOR] not in (ERASED,target[i:i+SECTOR])]
    require((fault is None and fault_at is None) or
            (fault in FAULTS and type(fault_at) is int and 1<=fault_at<=len(dirty)),
            'Invalid synthetic erase fault location')
    memory=bytearray(snapshot)
    confirmed=[]
    def report(attempted, ambiguous=None, complete=False):
        return dict(expected_erase_sectors=len(dirty),
                    attempted_erase_sectors=attempted,
                    confirmed_erase_sectors=len(confirmed),
                    confirmed_sector_indices=list(confirmed),
                    ambiguous_sector_index=ambiguous,
                    preparation_complete=complete,
                    prepared_sha256=hashlib.sha256(memory).hexdigest() if complete else None,
                    automatic_retries=0,resume_verified=False,
                    actual_device_verified=False,flash_allowed=False)
    for n,i in enumerate(dirty,1):
        current=fault if n==fault_at else None
        if current=='lost_before_apply':
            return None,report(n,i//SECTOR)
        if current=='power_loss_during_erase':
            # Illustrative partial change only, not a physical flash model.
            memory[i:i+SECTOR//2]=ERASED[:SECTOR//2]
            return None,report(n,i//SECTOR)
        memory[i:i+SECTOR]=ERASED
        if current=='lost_after_apply':
            return None,report(n,i//SECTOR)
        if current=='readback_mismatch':
            memory[i]=0
        if memory[i:i+SECTOR]!=ERASED:
            return None,report(n,i//SECTOR)
        confirmed.append(i//SECTOR)
    require(all(memory[i:i+SECTOR] in (ERASED,target[i:i+SECTOR])
                for i in range(0,len(target),SECTOR)),
            'Synthetic workspace preparation failed')
    return bytes(memory),report(len(dirty),complete=True)
