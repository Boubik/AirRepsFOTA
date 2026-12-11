"""Offline-only post-interruption evidence classification.

All identities, session IDs, installed-version labels and workspace samples
here are synthetic. Nothing in this module authorizes a device operation,
interprets a real FOTA state value, or proves a recovery path.
"""
from dataclasses import dataclass
import hashlib

from airreps.airreps_fota import require
from airreps.fota_codec import padded_package
from airreps.workspace_compare import ERASED
from airreps.workspace_status import SECTOR

SIDES=('left','right')
VERSIONS=('original','candidate','other','unknown')


@dataclass(frozen=True)
class Sample:
    session: str
    identity: str
    side: str
    role: str
    version: str
    workspace: bytes | None


def classify_workspace(package, snapshot):
    """Classify bytes without simulating any erase or program operation."""
    target=padded_package(package)
    counts=dict(matching=0,erased=0,other=0,unknown=0)
    if snapshot is None:
        counts['unknown']=len(target)//SECTOR
    else:
        require(isinstance(snapshot,bytes) and len(snapshot)==len(target),
                'Invalid synthetic workspace sample')
        for i in range(0,len(target),SECTOR):
            current=snapshot[i:i+SECTOR]
            if current==target[i:i+SECTOR]:
                counts['matching']+=1
            elif current==ERASED:
                counts['erased']+=1
            else:
                counts['other']+=1
    return dict(**counts,all_target_bytes_match=counts['matching']==len(target)//SECTOR)


def assess(packages, hashes, identities, previous, first, second):
    """Require two consistent synthetic observations after a failed replay.

    A changed Agent is acceptable only between the old and new sessions.
    A role change between observations, missing peer, or stale session is
    not sufficient evidence. No claim of live freshness is made.
    """
    from airreps.fota_plan import queue
    require(set(packages)==set(hashes)==set(identities)==set(SIDES),
            'Expected two physical sides')
    require(all(isinstance(v,str) and v for v in identities.values())
            and len(set(identities.values()))==2, 'Invalid synthetic reference identities')
    for side in SIDES:
        require(hashlib.sha256(packages[side]).hexdigest()==hashes[side],
                'Synthetic package mismatch')
    require(previous.get('simulation_complete') is False
            and previous.get('actual_device_verified') is False
            and previous.get('flash_allowed') is False
            and previous.get('agent') in SIDES, 'Expected interrupted synthetic replay')
    require(previous.get('package_sha256')==hashes, 'Previous synthetic package binding mismatch')
    steps=queue(previous['agent'])
    n=previous.get('stages_confirmed')
    require(type(n) is int and 0<=n<len(steps), 'Invalid confirmed stage prefix')
    step=steps[n]
    require(previous.get('failure_stage')==dict(side=step['side'],stage=step['stage']),
            'Failure stage differs from synthetic queue')
    commits=[s['side'] for s in steps[:n] if s['stage']=='commit']
    require(previous.get('simulated_commits')==commits,'Invalid confirmed commit prefix')
    result=dict(source='synthetic_reconciliation_only',observations_consistent=False,
                agent_changed=None,prior_confirmed_commits=commits,
                prior_commit_outcome_ambiguous=step['stage']=='commit',
                sides={},classification='insufficient_evidence',
                live_transaction_verified=False,recovery_verified=False,
                resume_verified=False,flash_allowed=False,automatic_retries=0)
    for group in (first,second):
        if not isinstance(group,(tuple,list)) or len(group)!=2 or not all(
                isinstance(s,Sample) for s in group):
            return dict(result,reason='missing_or_invalid_pair')
        if {s.side for s in group}!=set(SIDES) or {s.role for s in group}!={'agent','partner'}:
            return dict(result,reason='invalid_role_binding')
        if any(s.identity!=identities[s.side] for s in group):
            return dict(result,reason='identity_mismatch')
        if any(s.version not in VERSIONS for s in group):
            return dict(result,reason='invalid_version_label')
        if len({s.session for s in group})!=1 or not all(
                isinstance(s.session,str) and s.session and s.session!='integrated-model' for s in group):
            return dict(result,reason='invalid_or_stale_session')
    a={s.side:s for s in first}
    b={s.side:s for s in second}
    if a!=b:
        return dict(result,reason='observations_changed')
    agent=next(s.side for s in second if s.role=='agent')
    result.update(observations_consistent=True,agent_changed=agent!=previous['agent'])
    for side in SIDES:
        result['sides'][side]=dict(version_label=b[side].version,
                                   workspace=classify_workspace(packages[side],b[side].workspace))
    versions={s.version for s in second}
    if 'unknown' in versions or any(s.workspace is None for s in second):
        classification='incomplete_observations'
    elif 'other' in versions:
        classification='unexpected_version'
    elif len(versions)>1:
        classification='mixed_versions'
    elif versions=={'candidate'}:
        classification='both_candidate_labels_observed'
    elif step['stage']=='commit' or commits:
        classification='commit_outcome_unresolved'
    elif all(v['workspace']['all_target_bytes_match'] for v in result['sides'].values()):
        classification='both_workspaces_match_original_version_labels'
    else:
        classification='original_version_labels_workspace_not_matching'
    return dict(result,classification=classification,reason='manual_review_required')


def assess_journal(packages, hashes, identities, path, first, second, *, expected_head=None):
    """Classify fresh synthetic samples against a validated retained journal.

    A next unconfirmed stage is a queue boundary, not evidence it was sent.
    Without an externally retained head, even a complete-looking prefix may
    have lost a valid suffix. This API never returns a resumable transaction.
    """
    from airreps.transaction_journal import inspect
    j=inspect(path,expected_head=expected_head)
    require(j['package_sha256']==hashes, 'Journal package binding mismatch')
    require(j['simulation_complete'] is False, 'Journal already records both simulated commits')
    require(j['journal_state'] in ('aborted','interrupted_in_stage','interrupted_between_stages'),
            'Invalid interrupted journal state')
    step=j['next_unconfirmed_stage']
    require(step is not None,'Missing unconfirmed queue boundary')
    # assess validates the same queue prefix. The adapter uses the next stage
    # for conservative classification, not as a claim of a failed request.
    prior=dict(j,failure_stage=dict(side=step['side'],stage=step['stage']))
    r=assess(packages,hashes,identities,prior,first,second)
    return dict(r,history_source='retained_synthetic_journal',
                journal_state=j['journal_state'],
                retained_records_verified=j['records_verified'],
                retained_head_sha256=j['retained_head_sha256'],
                retained_head_matches_expected=j['retained_head_matches_expected'],
                retained_next_unconfirmed_stage=step,
                retained_stage_begin_recorded=j['journal_state']!='interrupted_between_stages',
                retained_commit_begin_unconfirmed=step['stage']=='commit' and
                    j['journal_state']!='interrupted_between_stages',
                prior_commit_outcome_unproven=True,
                journal_authenticity_verified=False,
                suffix_loss_detectable=False)


def exercise():
    """Check classification on actual interrupted synthetic transaction reports."""
    from airreps.integrated_replay import run
    from airreps.workspace_compare import synthetic_snapshots

    packages={'left':b'L'*4097,'right':b'R'*4097}
    hashes={s:hashlib.sha256(data).hexdigest() for s,data in packages.items()}
    identities={s:'synthetic-'+s for s in SIDES}
    snapshots={s:synthetic_snapshots(data) for s,data in packages.items()}
    cases=0
    for agent in SIDES:
        for failed_side in SIDES:
            for stage in ('fota_start','commit'):
                previous=run(packages,hashes,agent,control_fault=(failed_side,stage,'lost'))
                for new_agent in SIDES:
                    for versions,states,expected in (
                            (('original','original'),('identical','identical'),
                             'commit_outcome_unresolved' if stage=='commit' else 'both_workspaces_match_original_version_labels'),
                            (('original','original'),('erased','dirty'),
                             'commit_outcome_unresolved' if stage=='commit' else 'original_version_labels_workspace_not_matching'),
                            (('candidate','original'),('identical','identical'),'mixed_versions'),
                            (('candidate','candidate'),('identical','identical'),'both_candidate_labels_observed'),
                            (('original','other'),('identical','identical'),'unexpected_version'),
                            (('unknown','original'),('unknown','identical'),'incomplete_observations')):
                        samples=[Sample('synthetic-new-session',identities[s],s,
                                        'agent' if s==new_agent else 'partner',version,
                                        snapshots[s][state])
                                 for s,version,state in zip(SIDES,versions,states)]
                        r=assess(packages,hashes,identities,previous,samples,list(reversed(samples)))
                        require(r['observations_consistent'] is True and
                                r['agent_changed']==(new_agent!=agent) and
                                r['classification']==expected and
                                r['prior_confirmed_commits']==previous['simulated_commits'] and
                                r['prior_commit_outcome_ambiguous']==(stage=='commit') and
                                not r['flash_allowed'] and not r['resume_verified']
                                and not r['recovery_verified'] and r['automatic_retries']==0,
                                'Synthetic reconciliation classification mismatch')
                        cases+=1
    return dict(cases_checked=cases,synthetic_only=True,
                live_recovery_verified=False,flash_allowed=False)
