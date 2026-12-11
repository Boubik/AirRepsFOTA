"""Evidence catalog, not a command generator or live permission table."""
from types import MappingProxyType
from airreps.control_codec import PROFILE

# Each entry documents a command family, not every possible payload.
# Hardware evidence is scoped to the specific diagnostic profiles in this repo.
READS={
    0x1e08:('build','observed_s505_ble','direct'),
    0x0301:('sdk','legacy_diagnostic','direct'),
    0x1c00:('partition','observed_tws_profile','direct_and_relay'),
    0x1c07:('version','observed_s505_ble','direct_and_relay'),
    0x1c09:('identity','observed_s505_ble','direct_and_relay'),
    0x1c04:('state','observed_s505_ble','direct_and_relay'),
    0x0d00:('destinations','observed_s505_ble','direct'),
    0x0cd6:('battery_role_0','observed_s505_ble','direct_and_relay'),
    0x0403:('storage_read','observed_s505_ble','direct_and_relay'),
    0x0433:('workspace_status','legacy_dex_experimental','direct_and_relay'),
    0x0431:('workspace_hash','legacy_dex_experimental','direct_and_relay'),
}
CONTROLS={cid:stage for stage,(cid,_,_) in PROFILE.items()}
CONTROLS[0x0402]='program_page'


def describe(cid):
    if cid in READS:
        name,evidence,route=READS[cid]
        return dict(name=name,evidence=evidence,route_profile=route,
                    family='diagnostic',exact_profile_required=True)
    if cid in CONTROLS:
        return dict(name=CONTROLS[cid],evidence='legacy_dex_offline_only',
                    route_profile='legacy_direct_and_relay',family='update_control_or_data',
                    exact_profile_required=True)
    if cid==0x0d01:
        return dict(name='relay',evidence='observed_s505_ble',
                    route_profile='envelope',family='relay',exact_profile_required=True)
    return dict(name='unknown',evidence='unclassified',route_profile='unknown',
                family='unknown',exact_profile_required=True)


def catalog():
    return dict(scope='command_family_evidence_only',
                entries=[dict(command_id=f'0x{cid:04x}',**describe(cid))
                         for cid in sorted(set(READS)|set(CONTROLS)|{0x0d01})],
                sources=dict(legacy_dex_sha256='33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b',
                             hardware='docs/FOTA_RESEARCH.md',
                             modern_app='not_verified'),
                live_permission_from_catalog=False,flash_allowed=False)


def main():
    import json
    print(json.dumps(catalog(),indent=2))
    return 0
