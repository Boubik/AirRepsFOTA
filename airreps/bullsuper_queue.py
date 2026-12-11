"""Offline, APK-pinned BullSuper dual-stage queue research.

Queue.offer sites were traced to their object registers in the supplied DEX.
This is a nominal constructed queue, NOT runtime execution: partial-skip,
callbacks, timers, errors and actual firmware behavior can change the path.
No packet construction, transport, activation or recovery implementation.
"""
import argparse
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.bullsuper_factory import source_check, FOTA

B=FOTA+'Airoha1562FotaMgr;->'
E=FOTA+'AirohaFotaMgrEx1562'
PINS={
 B+'configAgentReady()V':'e492a1445a5b642d6a492c03769fba5409d4c850ad2a68d9116074eeda301c1f',
 B+'configPartnerReady()V':'7ab95ded1d843829929d35fc18dd13291724cca64342286524c2fd96eab18077',
 B+'configUpdateAgentFotaPartitionStages(Z)V':'a8ee34b0cac21d2ff9e33a7234215ff689e946846a19225fd21900ce0cc9a47e',
 B+'configUpdatePartnerFotaPartitionStages()V':'0cd8228fb72e17432c60f3508eed1b4b81088deb6b697c5d87a8a7e6866a70b5',
 B+'configUpdateAgentFileSystemStages()V':'e90fc07d6fe29a14a6b924e74d7ff4c30ed61f7f8fdbf4f9988f227fc25cdf15',
 B+'configUpdatePartnerFileSystemStages()V':'abdb50d5042f09b72ac978f0013e7cf30e0c67409c9191079867d0ed5feb74c7',
 B+'startUpdateDualFotaPartition(Ljava/lang/String;Ljava/lang/String;)V':'4b53bd3139f47e2585b3d4fb85e9e8e5b66cdfa217852624abe69ee9a22b3089',
 B+'startUpdateDualFileSystemPartition(Ljava/lang/String;Z)V':'e5d44b5486efa0285cf7b386f18e86bd32f3b600ff08d8b96ef55ce79dabce16',
 B+'startTwsCommit()V':'703d816c2b4a1b19b9df7abc406bcfd39d35f6597c4c283abde3f8fadf4b339d',
 B+'startTwsReset()V':'fb191b508ae3fb279a76418240760919168eda6b9ea1969e0847bfe21139610a',
 B+'startDualFota(Ljava/lang/String;Ljava/lang/String;Lcom/airoha/libfota1562/model/FotaDualSettings;)V':'29cfdad3da4e4da472871fef17c2b0dbde902a3e631a0f1dad8da337492d0bb6',
 E+'$2;->run()V':'62d4115b863b80371be98d3758e8c656e8e0e647f899da92e2b66b094beb2c85',
 B+'startTwsCommit(I)V':'0aa9fa88e4b2e3dc585e170db977dd09e94f5d4e63ccebb8c11142fde5eab88a',
 B+'startTwsReset(I)V':'3eed923cb5cdb66cb9c10d234d31e97fa140e520f987396ae7986cfbd57dbded',
 B+'actionAfterStageNotCompleted(I)V':'5ef6371b26a3a164a1ed62beb1a1db373642f1fea70431a36fa9227bf68f8f7d',
}
# (offer code-unit offset, normalized stage label). Roles refer to the
# constructor branch, not to verified physical left/right identity.
READY_A=((0x07,'battery'),(0x17,'suspend_dsp'))
READY_P=((0x07,'available_destinations'),(0x11,'battery'),(0x21,'suspend_dsp'))
TRANSFER_A=tuple(zip((0x0b,0x73,0x78,0x7d,0x82,0x87,0x8c,0x91,0x96,0x9b),
 ('query_partition','fota_start','start_transaction','erase_status','compare_partition',
  'unlock','erase','program','check_integrity','write_state')))
TRANSFER_P=((0x07,'available_destinations'),(0x15,'query_partition'))+TRANSFER_A[1:]
FS_A=tuple(zip((0x0b,0x58,0x5d,0x62,0x67,0x6c,0x71,0x7d),
 ('query_partition','fota_start','erase_status','compare_partition','unlock','erase','program','compare_filesystem')))
FS_P=tuple(zip((0x07,0x15,0x62,0x67,0x6c,0x71,0x76,0x7b,0x87),
 ('available_destinations','query_partition','fota_start','erase_status','compare_partition','unlock',
  'erase','program','compare_filesystem')))
OFFER_SITES={
 B+'configAgentReady()V':tuple(x[0] for x in READY_A),
 B+'configPartnerReady()V':tuple(x[0] for x in READY_P),
 B+'configUpdateAgentFotaPartitionStages(Z)V':tuple(x[0] for x in TRANSFER_A),
 B+'configUpdatePartnerFotaPartitionStages()V':tuple(x[0] for x in TRANSFER_P),
 B+'configUpdateAgentFileSystemStages()V':tuple(x[0] for x in FS_A),
 B+'configUpdatePartnerFileSystemStages()V':tuple(x[0] for x in FS_P),
 B+'startUpdateDualFotaPartition(Ljava/lang/String;Ljava/lang/String;)V':(0x5e,0x68),
 B+'startUpdateDualFileSystemPartition(Ljava/lang/String;Z)V':(0x3e,0x48,0x59,0x63),
 B+'startTwsCommit()V':(0x17,0x21,0x2b,0x35,0x3f,0x49),
 B+'startTwsReset()V':(0x17,0x21,0x2b,0x35,0x3f,0x49),
}
PHASES=('transfer','filesystem','commit','reset')
# These classifications are conservative project policy, not vendor proofs.
READ_STAGES=frozenset(('battery','available_destinations','query_partition','query_state'))
# Other stages have unverified or mutating effects; even a diagnostic name
# is not proof that BullSuper sends the exact allowed S505 request.


def queue(phase,agent,*,background=False):
    require(phase in PHASES and agent in ('left','right') and type(background) is bool,
            'Invalid hypothetical queue context')
    partner='right' if agent=='left' else 'left'
    rows=[]
    def add(role,method,sites):
        sig=B+method
        require(sig in PINS,'Missing evidence pin')
        for offset,stage in sites:
            rows.append(dict(index=len(rows)+1,side=agent if role=='agent' else partner,
                             role=role,stage=stage,source_method=sig,
                             offer_code_unit_offset=offset,
                             potentially_mutating=stage not in READ_STAGES))
    def ready(role):
        add(role,'configAgentReady()V' if role=='agent' else 'configPartnerReady()V',
            (READY_A if role=='agent' else READY_P)[:None if background else -1])
    if phase=='transfer':
        ready('partner')
        ready('agent')
        add('agent','configUpdateAgentFotaPartitionStages(Z)V',TRANSFER_A)
        add('partner','configUpdatePartnerFotaPartitionStages()V',TRANSFER_P)
        m='startUpdateDualFotaPartition(Ljava/lang/String;Ljava/lang/String;)V'
        add('agent',m,((0x5e,'query_state'),))
        add('partner',m,((0x68,'query_state'),))
    elif phase=='filesystem':
        ready('agent')
        ready('partner')
        add('agent','configUpdateAgentFileSystemStages()V',FS_A)
        add('partner','configUpdatePartnerFileSystemStages()V',FS_P)
        m='startUpdateDualFileSystemPartition(Ljava/lang/String;Z)V'
        for role,offset,name in (('partner',0x3e,'write_state'),('agent',0x48,'write_state'),
                                 ('agent',0x59,'query_state'),('partner',0x63,'query_state')):
            add(role,m,((offset,name),))
    else:
        m='startTwsCommit()V' if phase=='commit' else 'startTwsReset()V'
        names=('battery','check_integrity','commit') if phase=='commit' else (
            'battery','start_transaction','detach_reset')
        for name,a,b in zip(names,(0x17,0x2b,0x3f),(0x21,0x35,0x49)):
            add('partner',m,((a,name),))
            add('agent',m,((b,name),))
    return rows


def interruption(phase,agent,*,completed,in_flight,background=False):
    """Assess a synthetic nominal prefix, not a real device observation.

    Even an apparent completed prefix is not confirmation of device effects.
    Prior phases are unknown and no retry/resume/activation is authorized.
    """
    rows=queue(phase,agent,background=background)
    require(type(completed) is int and 0<=completed<=len(rows) and type(in_flight) is bool,
            'Invalid synthetic prefix')
    require(not in_flight or completed<len(rows),'No next stage for in-flight marker')
    prefix=rows[:completed]
    pending=rows[completed] if in_flight else None
    touched={r['side'] for r in prefix if r['potentially_mutating']}
    if pending and pending['potentially_mutating']:
        touched.add(pending['side'])
    commit_or_reset=[r for r in prefix+([pending] if pending else [])
                     if r['stage'] in ('commit','detach_reset')]
    return dict(scope='hypothetical_nominal_queue_prefix',phase=phase,agent=agent,
                nominal_stage_count=len(rows),completed_prefix_count=completed,
                in_flight_stage=pending,possible_effect_sides_in_this_phase=sorted(touched),
                activation_or_reset_outcome_unresolved=bool(commit_or_reset),
                prior_phase_effects_unknown=True,device_effects_verified=False,
                automatic_retry_allowed=False,resume_verified=False,recovery_verified=False,
                flash_allowed=False)


def exercise():
    count=0
    ambiguous=0
    for phase in PHASES:
        for agent in ('left','right'):
            for bg in (False,True):
                rows=queue(phase,agent,background=bg)
                for n in range(len(rows)+1):
                    for pending in (False,True) if n<len(rows) else (False,):
                        r=interruption(phase,agent,completed=n,in_flight=pending,background=bg)
                        count+=1
                        ambiguous+=r['activation_or_reset_outcome_unresolved']
    return dict(synthetic_prefix_cases=count,activation_or_reset_unresolved_cases=ambiguous,
                live_transaction_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    a=p.parse_args()
    try:
        evidence=source_check(a.apk,pins=PINS,offer_sites=OFFER_SITES)
        print(json.dumps(dict(scope='static_bullsuper_nominal_queue_research',
            source_check=evidence,
            phases={phase:{'active':queue(phase,'left'),'background':queue(phase,'left',background=True)}
                    for phase in PHASES},interruption_matrix=exercise(),
            actual_physical_side_mapping_verified=False,partial_skip_modeled=False,
            runtime_order_verified=False,activation_verified=False,recovery_verified=False,
            flash_allowed=False),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
