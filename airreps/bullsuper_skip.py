"""Offline transcription of selected BullSuper PartialSkip decisions.

Inputs are normalized hypothetical SDK map entries, not received packets.
The stricter completeness checks intentionally reject missing/ambiguous
evidence. No live skip decisions, resume operations or packet construction.
"""
import argparse
import itertools
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require
from airreps.bullsuper_factory import FOTA,source_check
from airreps.bullsuper_queue import PINS as QUEUE_PINS

C=FOTA+'stage/forSingle/FotaStage_14_ComparePartition;->'
PINS={
 C+'getSkipType(Ljava/lang/Byte;)Lcom/airoha/libfota1562/stage/IAirohaFotaStage$SKIP_TYPE;':'599a45196a8cb4527c3be5b9311089ec4e342b8cb4b01215368c382f7c68d164',
 C+'generateCmd(Ljava/lang/Byte;Ljava/util/List;)V':'4cc57b2c580889e7b86731ee6267193d8136e9b7b5ce8b9246c1fb7a6c517850',
 C+'genRacePackets()V':'44a903db92f555af76f3b4d9110258268d48a2e5df92fec948ee23ae9b510116',
 C+'isCompleted()Z':'348e1413d9312f2fe481e38a13f444f20ca731ffddb69aaaf31cc2c84cf73fdd',
 C+'parsePayloadAndCheckCompeted(I[BBI)Lcom/airoha/libbase/RaceCommand/packet/PacketStatusEnum;':'957b82a6dd722b7937a6c8cb5dc323625075bfae3f55bc0b6e41adf5382a3486',
 FOTA+'stage/FotaStage;->addStageForPartialSkip(Lcom/airoha/libfota1562/stage/IAirohaFotaStage$SKIP_TYPE;Lcom/airoha/libfota1562/stage/FotaStage;)V':'b2db7017dbbaa02cd9ae34254aa00022f44f870a3b994f345c3cdd5090aa3dba',
    FOTA+'stage/FotaStage;->getStagesForSkip(Lcom/airoha/libfota1562/stage/IAirohaFotaStage$SKIP_TYPE;)Ljava/util/LinkedList;':'a3b6357298ee12c77776a5a238628e7768f311be2c640eca70ff797a1b243342',
    FOTA+'Airoha1562FotaMgr;->reGenStageQueue(Lcom/airoha/libfota1562/stage/IAirohaFotaStage$SKIP_TYPE;)Ljava/util/Queue;':'638730bee5a80a0febfcd679ff695f59b0b45378a0101d8a4b7de01f5b33d257',
    **{k:v for k,v in QUEUE_PINS.items() if 'configUpdateAgentFotaPartitionStages' in k or 'configUpdatePartnerFotaPartitionStages' in k},
}

# Both direct and relay firmware constructors use the same normalized object
# registrations. These are static observations, not an executable queue filter.
REGISTRATIONS={
    'erase_status':{'Compare_stages':('compare_partition',),
                    'CompareErase_stages':('compare_partition','erase')},
    'compare_partition':{'Erase_stages':('erase',),'All_stages':('erase','program')},
}


def registrations():
    return dict(scope='static_firmware_skip_registration_observation',
                stage_object_registrations={role:REGISTRATIONS for role in ('agent','partner')},
                queue_regeneration_filters_registered_objects=True,
                integrity_and_state_not_registered_for_skip_here=True,
                complete_skip_execution_verified=False,actual_skip_allowed=False,flash_allowed=False)


def evaluate(*,last_expected=None,last_observed=None,last_diff=True,
             last_non_erased_address=None,last_partition_address=None,
             prefix_expected=None,prefix_observed=None,prefix_diff_flags=(),
             replies_complete=False):
    """Model getSkipType with explicit complete hypothetical map entries.

    last_diff is the incoming mIsDiff flag. It is cleared on digest equality,
    not necessarily set on mismatch. prefix_diff_flags represent the existing
    mTargetSHA256_1_pds entries. No range selection or packet parser is modeled.
    """
    for h in (last_expected,last_observed,prefix_expected,prefix_observed):
        require(h is None or type(h) is bytes and len(h)==32,'Expected SHA-256 digest or None')
    for a in (last_non_erased_address,last_partition_address):
        require(a is None or type(a) is int and 0<=a<=0xffffffff,'Invalid hypothetical address')
    require(type(last_diff) is bool and type(replies_complete) is bool,'Invalid boolean field')
    require(type(prefix_diff_flags) is tuple and len(prefix_diff_flags)<=4096 and
            all(type(x) is bool for x in prefix_diff_flags),'Invalid prefix flags')
    require(prefix_expected is not None or prefix_observed is None and not prefix_diff_flags,
            'Unexpected prefix evidence without target')
    decision=None
    reason='incomplete_comparison_evidence'
    after_last=last_diff
    after_prefix=prefix_diff_flags
    if replies_complete:
        if last_expected is None:
            require(last_observed is None,'Observed last digest without target')
            decision='None'
            reason='no_last_not_erased_digest_map_entry'
        elif (last_observed is not None and last_non_erased_address is not None and
              last_partition_address is not None and
              (prefix_expected is None or prefix_observed is not None and bool(prefix_diff_flags))):
            if last_expected==last_observed:
                after_last=False
            if prefix_expected is not None and prefix_expected==prefix_observed:
                after_prefix=(False,)*len(prefix_diff_flags)
                if not after_last and last_non_erased_address==last_partition_address:
                    decision='All_stages'
                    reason='matching_prefix_and_last_flag_at_final_partition'
                else:
                    decision='Erase_stages'
                    reason='matching_prefix_but_last_flag_or_address_differs'
            else:
                decision='Erase_stages'
                reason='no_prefix_target_or_prefix_digest_mismatch'
    contradiction=(last_expected is not None and last_observed is not None and
                   last_expected!=last_observed and not last_diff)
    return dict(scope='hypothetical_bullsuper_getSkipType',sdk_skip_label=decision,
                prior_last_flag_conflicts_with_digest=contradiction,
                reason=reason,last_diff_after=after_last,prefix_diff_flags_after=list(after_prefix),
                replies_complete_claimed=replies_complete,normalized_evidence_complete=decision is not None,
                original_sdk_missing_data_behavior_reproduced=False,
                range_selection_modeled=False,live_workspace_verified=False,
                actual_skip_allowed=False,resume_verified=False,flash_allowed=False)


def exercise():
    counts={}
    d0=b'\x00'*32
    d1=b'\x01'*32
    total=0
    for complete,has_last,last_match,diff,has_prefix,prefix_match,final in itertools.product((False,True),repeat=7):
        # Explicit absence of target implies absence of matching response.
        result=evaluate(last_expected=d0 if has_last else None,
                        last_observed=(d0 if last_match else d1) if has_last else None,
                        last_diff=diff,last_non_erased_address=0x244000 if has_last else None,
                        last_partition_address=(0x244000 if final else 0x245000) if has_last else None,
                        prefix_expected=d0 if has_prefix else None,
                        prefix_observed=(d0 if prefix_match else d1) if has_prefix else None,
                        prefix_diff_flags=(True,False) if has_prefix else (),
                        replies_complete=complete)
        label=result['sdk_skip_label'] or 'unknown'
        counts[label]=counts.get(label,0)+1
        total+=1
    return dict(synthetic_contexts=total,sdk_label_counts=counts,
                actual_skip_allowed=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    a=p.parse_args()
    try:
        evidence=source_check(a.apk,pins=PINS)
        print(json.dumps(dict(source_check=evidence,comparison_matrix=exercise(),skip_registration_observation=registrations(),
            observations=dict(separate_last_and_prefix_digest_maps=True,
                              all_stages_requires_last_diff_clear_and_final_address=True,
                              getSkipType_is_not_the_final_stage_aggregation=True,
                              sdk_labels_are_not_device_permissions=True),
            actual_skip_allowed=False,resume_verified=False,flash_allowed=False),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
