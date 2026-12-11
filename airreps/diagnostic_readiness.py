"""Conservative read-only diagnostic summary, never a flash readiness gate."""
from airreps.workspace_status import workspace_record

SIDES=('left','right')
ADVISORY_MIN=80
ADVISORY_MAX_SPREAD=5


def evaluate(report):
    """Summarize evidence from one collection, with illustrative battery thresholds.

    Role-0 values are not verified physical battery measurements. Neither
    repeated bindings nor a successful collection establishes future stability.
    """
    blockers=[]
    complete=(report.get('information_complete') is True and
              report.get('reference_binding_verified') is True and
              report.get('phase')=='complete' and not report.get('error'))
    if not complete:
        blockers.append('incomplete_or_failed_collection')
    sides=report.get('sides')
    roles={}
    partitions=False
    states={}
    if isinstance(sides,dict) and set(sides)==set(SIDES) and all(
            isinstance(sides[s],dict) for s in SIDES):
        roles={s:sides[s].get('role') for s in SIDES}
        states={s:sides[s].get('state_hex') for s in SIDES}
        identity=all(sides[s].get('model')=='S505_cc ultra' and
                     sides[s].get('hardware')=='AB1562AE_ENC+' and
                     sides[s].get('version')=='31.6.505.23' for s in SIDES)
        try:
            for s in SIDES:
                workspace_record(sides[s].get('candidate_partitions'))
            partitions=True
        except (ValueError,TypeError,AttributeError):
            pass
    else:
        identity=False
    roles_valid=roles in ({'left':'agent','right':'partner'},{'left':'partner','right':'agent'})
    if not identity or not roles_valid:
        blockers.append('identity_or_role_evidence_missing')
    if not partitions:
        blockers.append('candidate_partition_layout_not_confirmed')
    dest=report.get('available_destinations')
    destination_match=isinstance(dest,dict) and dest.get('matches_partner_found_trace') is True
    if not destination_match:
        blockers.append('known_destination_pattern_not_observed')
    battery=report.get('battery')
    summaries={}
    bound=False
    if isinstance(battery,dict):
        bound=(roles_valid and battery.get('route_binding_verified') is True and
               roles.get(battery.get('agent_side'))=='agent' and
               roles.get(battery.get('partner_side'))=='partner')
        for role,key in (('agent','role_0_percent_samples'),('partner','partner_role_0_percent_samples')):
            values=battery.get(key)
            if isinstance(values,list) and len(values)==2 and all(type(v) is int and 0<=v<=100 for v in values):
                summaries[role]=dict(minimum=min(values),maximum=max(values),
                                     spread=max(values)-min(values))
    samples_valid=len(summaries)==2 and bound and complete
    low=samples_valid and any(v['minimum']<ADVISORY_MIN for v in summaries.values())
    unstable=samples_valid and any(v['spread']>ADVISORY_MAX_SPREAD for v in summaries.values())
    if not samples_valid:
        blockers.append('incomplete_route_bound_battery_samples')
    if low:
        blockers.append('role_0_sample_below_advisory_threshold')
    if unstable:
        blockers.append('role_0_sample_spread_above_advisory_threshold')
    reconnects=report.get('reconnects')
    no_reconnect=type(reconnects) is int and reconnects==0
    if not no_reconnect:
        blockers.append('no_reconnect_free_collection_evidence')
    # These are research blockers, not conditions automatically cleared by a
    # report. FFFF is unknown and no other real state is authorized either.
    diagnostic_observations_consistent=not blockers
    blockers.extend(('physical_battery_mapping_unverified','fota_state_semantics_unverified',
                     'approved_upgrade_path_unverified','live_transaction_unverified','recovery_unverified'))
    return dict(scope='read_only_diagnostic_summary',diagnostic_observations_consistent=diagnostic_observations_consistent,
                known_identity_and_roles_observed=complete and identity and roles_valid,
                candidate_layout_matches_profile=complete and partitions,
                destination_pattern_matches=complete and destination_match,
                battery_route_samples=summaries if samples_valid else {},
                role_0_advisory_minimum=ADVISORY_MIN,role_0_advisory_max_spread=ADVISORY_MAX_SPREAD,
                role_0_advisory_pass=bool(samples_valid and not low and not unstable),
                reconnect_free_collection_observed=complete and no_reconnect,
                fota_state_hex=states if complete else {},
                blockers=blockers,physical_battery_mapping_verified=False,
                power_readiness_verified=False,fota_state_ready_verified=False,
                future_link_stability_verified=False,upgrade_path_verified=False,
                recovery_verified=False,flash_allowed=False)
