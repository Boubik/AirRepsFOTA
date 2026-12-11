"""Offline transcription of two BullSuper 1562 dual-state handlers.

Pinned to the inspected APK and instruction bodies. These actions are SDK
observations, not device state definitions or permission to act. No transport.
"""
import argparse
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.sdk_compare import collect, NEW

APK_SHA256='3e95f13914fcf8ff3154eeec9cbb0426ca2006e620e5db5206f6e4ed152eb61c'
BODY_HASHES={
    'Airoha1562FotaMgr;->handleTwsQueriedStates()V':'b78ad7508b65d3d1998c54fbccf345d9414c54d968490d65705deaf6acdd112a',
    'AirohaFotaMgrEx1562;->handleTwsQueriedStates()V':'6446a540d4689cccb23efeca99aa1f83e3018aa98b9180c083433c2ee0f223d9',
    'Airoha1562FotaMgr;->startUpdateDualFotaPartition(Ljava/lang/String;Ljava/lang/String;)V':'4b53bd3139f47e2585b3d4fb85e9e8e5b66cdfa217852624abe69ee9a22b3089',
    'Airoha1562FotaMgr;->startTwsCommit()V':'703d816c2b4a1b19b9df7abc406bcfd39d35f6597c4c283abde3f8fadf4b339d',
    'Airoha1562FotaMgr;->startTwsReset()V':'fb191b508ae3fb279a76418240760919168eda6b9ea1969e0847bfe21139610a',
    'Airoha1562FotaMgr;->setAgentFotaState([B)V':'1523fdbf074e52aa0998cc2f959d1ae7f4b2f4db7756fff6550080e26607333e',
    'Airoha1562FotaMgr;->setClientFotaState([B)V':'cf2fb034c6398ec7c8d22bd7438776aa37176c1f5c1340a7376305ce310a292b',
}
RESTORE=0x0101
TRANSFER=0x0311
RESET=0x0322
FFFF=0xffff
ACTIONS=('UNKNOWN','StartFota','RestoreNewFileSystem','TwsCommit','Reset','FotaComplete')


def state_value(raw):
    require(type(raw) is str and len(raw)==4 and all(c in '0123456789abcdefABCDEF' for c in raw),
            'Expected two raw little-endian state bytes in hex')
    return int.from_bytes(bytes.fromhex(raw),'little')


def source_check(path):
    r=collect(path)
    require(r['apk_sha256']==APK_SHA256,'Unexpected BullSuper APK digest')
    matches={}
    for m in r['methods']:
        name=m['signature'].removeprefix(NEW)
        if name in BODY_HASHES:
            require(name not in matches,'Duplicate pinned method')
            matches[name]=m['instruction_sha256']
    require(matches==BODY_HASHES,'Pinned method bodies differ')
    return dict(apk_sha256=APK_SHA256,matched_method_bodies=len(matches),
                method_body_hashes_match=True,publisher_authenticity_verified=False)


def evaluate(agent,partner,*,manager,flash_operation_allowed=False,
             needs_filesystem=False,reopen=False,busy=False,starting=False,acting='UNKNOWN'):
    """Return ordered abstract effects, preserving duplicate SDK notifications.

    The flags describe hypothetical Java fields, not verified device facts.
    Only the inspected handler is modeled, not its callees or all SDK events.
    """
    require(all(type(x) is int and 0<=x<=0xffff for x in (agent,partner)),'Invalid state value')
    require(manager in ('base','ex') and acting in ACTIONS,'Unknown manager/action')
    require(all(type(x) is bool for x in (flash_operation_allowed,needs_filesystem,reopen,busy,starting)),
            'Expected explicit boolean context')
    events=[]
    def notify(action):
        events.append('notify:'+action)
    if manager=='base':
        if flash_operation_allowed:
            notify('StartFota')
        if agent==partner==RESTORE:
            notify('RestoreNewFileSystem')
        elif agent==RESTORE or partner==RESTORE:
            notify('StartFota')
        elif agent==partner==TRANSFER:
            notify('TwsCommit')
            events.append('call:startTwsCommit')
        elif agent==partner==RESET:
            notify('Reset')
            events.append('call:startTwsReset')
        elif flash_operation_allowed:
            notify('StartFota')
    else:
        if agent==partner==RESTORE:
            if not needs_filesystem:
                if reopen:
                    events.extend(('queue:StartTranscationRelay','queue:StartTranscation'))
                    notify('FotaComplete')
                else:
                    notify('StartFota')
            elif not busy and acting=='UNKNOWN':
                events.append('field:acting=StartFota')
            else:
                events.append('listener:RestoreNewFileSystem')
                notify('RestoreNewFileSystem')
        elif agent==partner==FFFF and not busy and acting=='UNKNOWN':
            pass
        elif agent==partner==FFFF and acting=='Reset':
            notify('FotaComplete')
        elif agent==partner==TRANSFER:
            if starting:
                events.append('field:starting=false')
                notify('StartFota')
            elif needs_filesystem:
                events.extend(('progress:partner=50','notifyTransferCompleted'))
            else:
                events.extend(('progress:partner=100','notifyTransferCompleted'))
        elif agent==partner==RESET:
            if starting:
                events.append('field:starting=false')
                notify('RestoreNewFileSystem')
            else:
                events.extend(('progress:partner=100','notifyTransferCompleted'))
        else:
            notify('StartFota')
    return dict(scope='offline_bullsuper_handler_transcription',manager=manager,
                agent_state=f'0x{agent:04x}',partner_state=f'0x{partner:04x}',
                hypothetical_context=dict(flash_operation_allowed=flash_operation_allowed,
                    needs_filesystem=needs_filesystem,reopen=reopen,busy=busy,starting=starting,acting=acting),
                abstract_effects=events,source_apk_sha256=APK_SHA256,
                actual_device_state_semantics_verified=False,
                manager_selection_verified=False,upgrade_path_verified=False,
                recovery_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    p.add_argument('agent_hex')
    p.add_argument('partner_hex')
    p.add_argument('--manager',required=True,choices=('base','ex'))
    for flag in ('flash-operation-allowed','needs-filesystem','reopen','busy','starting'):
        p.add_argument('--'+flag,action='store_true')
    p.add_argument('--acting',choices=ACTIONS,default='UNKNOWN')
    a=p.parse_args()
    try:
        evidence=source_check(a.apk)
        result=evaluate(state_value(a.agent_hex),state_value(a.partner_hex),manager=a.manager,
                        flash_operation_allowed=a.flash_operation_allowed,needs_filesystem=a.needs_filesystem,
                        reopen=a.reopen,busy=a.busy,starting=a.starting,acting=a.acting)
        print(json.dumps(dict(result,source_check=evidence),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
