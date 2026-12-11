"""Pinned BullSuper SDK factory and activation-dispatch observations.

These are static source findings, not instructions to operate a device.
In particular the SDK's fallback reset branch is NOT a recovery procedure.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

from airreps.airreps_fota import require
from airreps.apk_inventory import MAX_APK, MAX_DEX
from airreps.dex_methods import methods
from airreps.bullsuper_states import APK_SHA256, BODY_HASHES

DEX_SHA256='2971991a724b61f8880138168074692777210b65b20f0db6c9ac97eb127cd17b'
SDK='Lcom/airoha/sdk/'
FOTA='Lcom/airoha/libfota1562/'
PINS={
    SDK+'AirohaSDK$1;-><clinit>()V':'1c696e297785716a2768c43b88770ef5ac8a08198a9ef3581c5d9aff467cbcee',
    SDK+'AirohaSDK;->getAirohaFotaControl()Lcom/airoha/sdk/api/ota/AirohaFOTAControl;':'55f8ee50808380dd03284135e60eec37665efbf9712ffbeadace19c379ce1105',
    SDK+'AB1562FotaControl;-><init>(Lcom/airoha/sdk/AirohaConnector;)V':'9926000c0f74187b867690a11f8726cae6ace0cc4514c018f357702e833c72fe',
    SDK+'AB1562FotaControl;->applyNewFirmware(I)Z':'877e09e18cc6ef9b8b4d67d84f72782e15cbfdf70f51e8266575f918a5c62642',
    SDK+'AB1562FotaControl;->startDataTransfer(Lcom/airoha/sdk/api/ota/FotaSettings;Lcom/airoha/sdk/api/ota/AirohaFOTAControl$AirohaFOTAStatusListener;)Z':'3c0169be2b6f43dc90605c0ec2f866b0db1dcf5bb3b1b67211e34d73da7156d8',
    FOTA+'AirohaFotaMgrEx1562;->startCommitProcess(I)V':'f738347255e892c2641297d5de6afe85ad4a21f3c926b2a6ed183090f31ff4ad',
    FOTA+'AirohaFotaMgrEx1562;-><init>(Ljava/lang/String;Lcom/airoha/liblinker/AirohaLinker;Lcom/airoha/liblinker/model/LinkParam;)V':'74264e6fcd7f432a3a703f906c6d5ff7d95a78bd92e19b339eda1bb6c9583bd9',
    **{FOTA+k:v for k,v in BODY_HASHES.items()},
}
CONTROLLERS={
    'AB155x':'AB155xFotaControl',
    'AB1562':'AB1562FotaControl',
    'AB1562E':'AB1562FotaControl',
    'AB1568':'AB1568FotaControl',
    'AB1565_DUAL':'AB1568RelayFotaControl',
    'AB1568_DUAL':'AB1568RelayFotaControl',
}


def verify_methods(inventory, *, pins=PINS):
    actual={}
    for m in inventory:
        sig=m['signature']
        if sig in pins:
            require(sig not in actual,'Duplicate pinned method')
            actual[sig]=m['instruction_sha256']
    require(actual==pins,'Pinned factory or handler instruction body mismatch')
    return len(actual)


def verify_offer_sites(inventory, expected):
    actual={}
    for m in inventory:
        sig=m['signature']
        if sig not in expected:
            continue
        require(sig not in actual,'Duplicate queue-constructor method')
        actual[sig]=tuple(x['code_unit_offset'] for x in m['invoke_references']
                          if x['target']=='Ljava/util/Queue;->offer(Ljava/lang/Object;)Z')
    require(actual==expected,'Pinned Queue.offer sites differ')
    return sum(map(len,actual.values()))


def source_check(path, *, pins=PINS, offer_sites=None):
    with Path(path).open('rb') as f:
        raw=f.read(MAX_APK+1)
    require(0<len(raw)<=MAX_APK and hashlib.sha256(raw).hexdigest()==APK_SHA256,
            'Unexpected BullSuper APK digest')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(z.getinfo('classes.dex').file_size<=MAX_DEX,'Invalid primary DEX size')
        d=z.read('classes.dex')
    require(hashlib.sha256(d).hexdigest()==DEX_SHA256,'Unexpected primary DEX digest')
    found=[]
    prefixes=(SDK,FOTA)
    if any(sig.startswith('Lcom/airoha/libutils/CRC8;->') for sig in pins):
        prefixes+=('Lcom/airoha/libutils/CRC8;',)
    for owner in ('Lcom/airoha/libbase/RaceCommand/packet/RacePacket;',
                  'Lcom/airoha/libbase/relay/RaceCmdRelayPass;',
                  'Lcom/airoha/libbase/relay/Dst;',
                  'Lcom/airoha/liblinker/host/TxScheduler;',
                  'Lcom/airoha/libbase/relay/RelayRespExtracter;',
                  'Lcom/airoha/libutils/Converter;'):
        if any(sig.startswith(owner+'->') for sig in pins):
            prefixes+=(owner,)
    for prefix in prefixes:
        found.extend(methods(d,class_prefix=prefix)['methods'])
    report=dict(apk_sha256=APK_SHA256,dex_sha256=DEX_SHA256,
                matched_method_bodies=verify_methods(found,pins=pins),publisher_authenticity_verified=False)
    if offer_sites is not None:
        report['matched_queue_offer_sites']=verify_offer_sites(found,offer_sites)
    return report


def describe(chip,protocol,*,connector_available,chip_initialized):
    require(type(chip) is str and type(protocol) is str,'Expected explicit SDK labels')
    require(type(connector_available) is bool and type(chip_initialized) is bool,'Expected boolean context')
    controller=CONTROLLERS.get(chip) if connector_available and chip_initialized else None
    ex=controller=='AB1562FotaControl'
    # The input is a hypothetical SDK enum, not a chip inferred from model name.
    return dict(scope='static_bullsuper_factory_observation',
                hypothetical_chip_enum=chip,hypothetical_protocol=protocol,
                connector_available=connector_available,chip_initialized=chip_initialized,
                controller=controller,manager='AirohaFotaMgrEx1562' if ex else None,
                link_parameter=('GattLinkParam' if protocol=='PROTOCOL_BLE' else
                                'SppLinkParam' if protocol=='PROTOCOL_SPP' else None) if ex else None,
                distinct_transfer_and_apply_api_observed=ex,
                actual_device_chip_enum_verified=False,actual_device_manager_verified=False,
                upgrade_path_verified=False,recovery_verified=False,flash_allowed=False)


def activation_observation():
    # Describe the branching structure, without recommending either branch or
    # using it as a decision function for captured device state.
    return dict(api='applyNewFirmware(I)Z',
                delegates_to='AirohaFotaMgrEx1562.startCommitProcess(I)V',
                observed_dispatch_depends_on=['mIsTws','mAgentFotaState'],
                partner_state_checked_in_this_dispatch=False,
                nonmatching_state_falls_into_reset_branch=True,
                lock_is_not_device_safety_proof=True,
                transfer_callback_is_not_activation_proof=True,
                reset_branch_is_not_verified_recovery=True,flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk',type=Path)
    a=p.parse_args()
    try:
        source=source_check(a.apk)
        print(json.dumps(dict(source_check=source,
            hypothetical_factory_cases=[describe(c,p,connector_available=True,chip_initialized=True)
                 for c in CONTROLLERS for p in ('PROTOCOL_BLE','PROTOCOL_SPP')],
            activation_observation=activation_observation(),
            actual_device_manager_verified=False,flash_allowed=False),indent=2))
        return 0
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
