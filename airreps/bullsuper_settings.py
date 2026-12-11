"""Pinned BullSuper settings and filesystem-detection research, offline only.

Do not interpret the SDK's partition heuristic as S505 compatibility or
permission to update. No packet transmission, file rename or update API.
"""
import argparse
import json
from pathlib import Path
import sys

from airreps.airreps_fota import require, decode_query
from airreps.bullsuper_factory import source_check, SDK, FOTA

S=SDK+'api/ota/FotaSettings'
M=FOTA+'AirohaFotaMgrEx1562;'
B=FOTA+'Airoha1562FotaMgr;'
C=SDK+'AB1562FotaControl;'
PINS={
    S+';-><init>(Lcom/airoha/sdk/api/ota/FotaSettings$FotaTypeEnum;Lcom/airoha/sdk/api/ota/FotaSettings$FotaTargetEnum;Ljava/lang/String;Ljava/lang/String;)V':'733e030b20c366dc043f5a2954ed9c06a630fa5de57e86f8eab437c6b7029f39',
    S+';->isBackgroundFOTA()Z':'e26cce673bb5a51f981a8b7304a6567cde932813f6f5f75c13629acd343115ec',
    S+';->setBackgroundFOTA(Z)V':'5bf2c4006c3d09d4f487efb9d7daed20cd39ca151dc5c2b84f5b961324a07c95',
    S+'$1;-><clinit>()V':'32a3f2ce16dfccf21eb6d27aab4a761e621e5f9ab9f0c605d61831e4f1709a3c',
    SDK+'AB1562FotaControl$4;-><clinit>()V':'1c41783c9d62cbea2c127bce38ea3a61519896c9d547fe442094b137400d0c0f',
    C+'->startDataTransfer(Lcom/airoha/sdk/api/ota/FotaSettings;Lcom/airoha/sdk/api/ota/AirohaFOTAControl$AirohaFOTAStatusListener;)Z':'3c0169be2b6f43dc90605c0ec2f866b0db1dcf5bb3b1b67211e34d73da7156d8',
    M+'->setFilePath(Ljava/lang/String;Ljava/lang/String;)V':'b38b0998d7615f3785cf05b0fa9c7de4a9c342465d8b5a48c44d2ed51a7829b0',
    M+'->setFilePath(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V':'ee65d6715d519c53dbdd519fbc2db68103d3b6c4dfc31b2d04cbf37651fa3c83',
    M+'->start(Lcom/airoha/liblinker/model/LinkParam;IZZZI)V':'66b4bf7938011784b494d5e8154458bc1ddd6cefbb8bae09e956da27aeb4b6ef',
    B+'->queryDualFotaInfo()V':'6b2faebb056b34c23e90476b53d1520c20b75be12d0ca10a83928647da2bea33',
    B+'->createQueryFotaAndFilesystemPartitionInfos()[Lcom/airoha/libfota1562/stage/forTws/QueryPartitionInfo;':'3ee1d54bd6ab8a5ba728e38305b33a860446e2882ceec6c1367fd87c373f2d67',
    B+'->setNeedToUpdateFileSystem(Z)V':'ffefdc97f53a758f0775051148ef3333b0e316030cfcb33236ea169ecd864ea4',
    FOTA+'stage/forSingle/FotaStage_00_QueryPartitionInfo;->extractPartitionInfoFromPacket([B)V':'c05a4b54d20fafd819ca1cf49ba928cf5f67761017e53d6793de31874d393d00',
    FOTA+'stage/forTws/RespQueryPartitionInfo;->extractRespPartitionInfo([B)[Lcom/airoha/libfota1562/stage/forTws/RespQueryPartitionInfo;':'58bded123e4c27d6070d0b80a741677e8140c637a849ae0725cbb0bf57b8f2cc',
    SDK+'AB1562FotaControl$3;->onFileSystemTypeReceived(Z)V':'66c6e043734240b43b2d2797c2c27d54043eed20e6ecea009bf6a1860f10e75d',
    C+'->access$502(Lcom/airoha/sdk/AB1562FotaControl;Z)Z':'fa28309e94e251f68c830d8ccb06239574e332024fe4c18da9e97897ad54f804',
}


def observations():
    return dict(scope='pinned_bullsuper_settings_research',
                sdk_constructor_defaults=dict(battery_threshold=50,partial_read_flash_length_kb=512,
                                              fota_mode_assigned_in_constructor=False),
                sdk_mode_to_background={'Active':False,'Background':True,'Adaptive':True},
                sdk_types=['Typical','SpecialUpgrade'],sdk_targets=['Single','Dual'],
                filesystem_flag_source='direct_partition_response_callback',
                filesystem_path_convention='replace FotaPackage with FileSystemImage in left path',
                special_upgrade_is_separate_path_selection=True,
                sdk_information_queue_contains_nv_mutation_stages=True,
                sdk_information_queue_safe_to_copy=False,
                physical_battery_threshold_verified=False,
                filesystem_requirement_verified=False,flash_allowed=False)


def hypothetical_callback(records):
    """Transcribe only the direct stage's two-record address comparison.

    This takes normalized decoded records, not arbitrary SDK input bytes.
    No callback for a record count other than two. The SDK compares address
    equality only when both recipients are FF; it does not compare length.
    """
    require(isinstance(records,list) and len(records)<=255,'Invalid partition record list')
    for r in records:
        require(isinstance(r,dict) and type(r.get('selector')) is int and 0<=r['selector']<=255
                and type(r.get('candidate_start')) is int and 0<=r['candidate_start']<=0xffffffff,
                'Invalid recipient/address record')
    if len(records)!=2:
        return None
    a,b=records
    return a['selector']==b['selector']==255 and a['candidate_start']==b['candidate_start']


def compare_partition_replies(agent_hex,partner_hex):
    """Re-decode existing S505 observations and apply a hypothetical SDK rule.

    The direct callback is not attributed to the relay handler. The relay
    comparison is explicitly counterfactual; it cannot establish device state.
    """
    for raw in (agent_hex,partner_hex):
        require(type(raw) is str and 0<len(raw)<=512 and len(raw)%2==0 and
                all(c in '0123456789abcdefABCDEF' for c in raw),'Invalid raw response hex')
    a=decode_query('tws_partition',bytes.fromhex(agent_hex))['records']
    b=decode_query('tws_partition_partner',bytes.fromhex(partner_hex))['records']
    return dict(scope='counterfactual_sdk_partition_comparison',
                direct_records=a,relay_records=b,
                direct_sdk_callback_model=hypothetical_callback(a),
                relay_counterfactual_same_rule=hypothetical_callback(b),
                relay_callback_behavior_verified=False,
                sdk_manager_selected_on_device_verified=False,
                same_pair_and_freshness_verified=False,
                filesystem_requirement_verified=False,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    p.add_argument('--probe',type=Path,help='Optional previously captured probe.json')
    a=p.parse_args()
    try:
        evidence=source_check(a.apk,pins=PINS)
        result=dict(observations(),source_check=evidence)
        if a.probe is not None:
            with a.probe.open('rb') as f:
                raw=f.read(1024*1024+1)
            require(0<len(raw)<=1024*1024,'Invalid probe report size')
            q=json.loads(raw)['queries']
            result['partition_comparison']=compare_partition_replies(q['tws_partition']['hex'],
                                                                    q['tws_partition_partner']['hex'])
        print(json.dumps(result,indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
