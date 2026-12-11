"""Offline transaction event guard; synthetic events, never device commands.

The queue is reconstructed from AB1562_UT. FlyCC resource strings corroborate
cancellation categories, not their wire values. This guard intentionally has
no resume, retry, transport, persistence or activation API.
"""
from dataclasses import dataclass
import re

CANCELLATIONS = (
    'agent_lost', 'sp_lost', 'timeout', 'not_allowed', 'fota_fail',
    'unexpected_rho_ongoing', 'unexpected_rho_done', 'bluetooth_off',
)
MUTATING_STAGES = frozenset(('suspend_dsp','fota_start','start_transaction',
                            'unlock','erase','program','write_state','stop','commit'))


@dataclass(frozen=True)
class Event:
    session: str
    index: int
    side: str
    role: str
    stage: str
    status: int = 0
    package_sha256: str | None = None


class Transaction:
    def __init__(self, steps, hashes, session):
        if not isinstance(session,str) or not session:
            raise ValueError('Missing synthetic session ID')
        if set(hashes)!= {'left','right'} or any(not isinstance(v,str) or
                re.fullmatch('[0-9a-f]{64}',v) is None for v in hashes.values()):
            raise ValueError('Expected two SHA256 package identities')
        if hashes['left']==hashes['right']:
            raise ValueError('Distinct physical packages required')
        if not steps:
            raise ValueError('Empty transaction')
        self.steps=tuple((s['side'],s['role'],s['stage']) for s in steps)
        roles={s:r for s,r,_ in self.steps}
        if set(roles)!= {'left','right'} or set(roles.values())!= {'agent','partner'} or any(
                roles.get(s)!=r for s,r,_ in self.steps):
            raise ValueError('Invalid or changing role mapping')
        self.hashes=dict(hashes)
        self.session=session
        self.index=0
        self.pending=None
        self.integrity=set()
        self.marked=set()
        self.stopped=set()
        self.committed=[]
        self.failed=None
        self.uncertain=False
        self.mutation_confirmed=False

    def _abort(self, reason):
        if self.failed is None and self.index<len(self.steps):
            self.uncertain=bool(self.committed) or (
                self.pending is not None and self.pending.stage in MUTATING_STAGES)
            self.failed=reason
            self.pending=None
        return False

    def cancel(self, reason):
        if reason not in CANCELLATIONS:
            raise ValueError('Unknown modeled cancellation')
        return self._abort(reason)

    def begin(self):
        if self.failed is not None or self.index>=len(self.steps):
            raise ValueError('Transaction terminal')
        if self.pending is not None:
            self._abort('multiple outstanding stages')
            raise ValueError('Already awaiting confirmation')
        side,role,stage=self.steps[self.index]
        if stage=='write_state' and side not in self.integrity:
            self._abort('integrity missing')
            raise ValueError('Integrity missing')
        if stage=='stop' and self.marked!=set(self.hashes):
            self._abort('both states not marked')
            raise ValueError('Both states not marked')
        if stage=='commit' and (self.integrity!=set(self.hashes) or
                self.marked!=set(self.hashes) or self.stopped!=set(self.hashes)):
            self._abort('commit prerequisites missing')
            raise ValueError('Commit prerequisites missing')
        if stage=='commit' and role!=('partner' if not self.committed else 'agent'):
            self._abort('commit order mismatch')
            raise ValueError('Commit order mismatch')
        self.pending=Event(self.session,self.index,side,role,stage)
        return self.pending

    def accept(self, event):
        if self.failed is not None or self.index>=len(self.steps):
            return False
        p=self.pending
        if p is None or not isinstance(event,Event) or (
                event.session,event.index,event.side,event.role,event.stage)!=(
                p.session,p.index,p.side,p.role,p.stage):
            return self._abort('unexpected confirmation')
        if type(event.status) is not int or event.status!=0:
            return self._abort('unaccepted status')
        # These digest fields are simulator evidence, not a proposed wire
        # format or a claim that device integrity responses contain hashes.
        if p.stage=='check_integrity':
            if event.package_sha256!=self.hashes[p.side]:
                return self._abort('package integrity mismatch')
            self.integrity.add(p.side)
        elif event.package_sha256 is not None:
            return self._abort('unexpected digest')
        if p.stage=='write_state':
            self.marked.add(p.side)
        elif p.stage=='stop':
            self.stopped.add(p.side)
        elif p.stage=='commit':
            self.committed.append(p.side)
        if p.stage in MUTATING_STAGES:
            self.mutation_confirmed=True
        self.index+=1
        self.pending=None
        return True

    def report(self):
        return dict(stages_confirmed=self.index, terminal_reason=self.failed,
                    simulation_complete=self.failed is None and self.index==len(self.steps)
                    and len(self.committed)==2 and self.pending is None,
                    simulated_commits=list(self.committed),
                    ambiguous_mutation=self.uncertain, automatic_retries=0,
                    requires_reconciliation=self.failed is not None and (self.mutation_confirmed or self.uncertain),
                    live_transaction_verified=False,resume_verified=False,flash_allowed=False)


def exercise(steps, hashes):
    """Test every boundary against every newer-app cancellation category."""
    from dataclasses import replace
    good=Transaction(steps,hashes,'simulation')
    def success(tx):
        e=tx.begin()
        return replace(e,package_sha256=hashes[e.side]) if e.stage=='check_integrity' else e
    for _ in steps:
        if not good.accept(success(good)):
            raise ValueError('Nominal transaction rejected')
    if not good.report()['simulation_complete']:
        raise ValueError('Incomplete nominal transaction')
    cases=0
    for index in range(len(steps)):
        for reason in CANCELLATIONS:
            tx=Transaction(steps,hashes,'simulation')
            for _ in range(index):
                if not tx.accept(success(tx)):
                    raise ValueError('Prefix rejected')
            late=success(tx)
            tx.cancel(reason)
            if tx.accept(late) or tx.report()['simulation_complete'] or tx.report()['flash_allowed']:
                raise ValueError('Cancelled transaction advanced')
            cases+=1
    return dict(success=good.report(), cancellation_cases_checked=cases,
                cancellation_categories=list(CANCELLATIONS), source='synthetic event model')
