"""Durable historical digest observations, not a live snapshot or FOTA resume.

The caller holds the existing backup directory advisory lock. Only local
checkpoint metadata is written here; no transport or packet construction.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid

from airreps.airreps_fota import require

SCHEMA='airreps-workspace-map-observations-v1'
MAX_BYTES=128*1024


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def digest_ok(value):
    return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value)


class MapProgress:
    def __init__(self,root,refs,sides,windows,length):
        self.root=Path(root)
        require(not self.root.is_symlink(),'Map progress directory must not be a symlink')
        self.root.mkdir(mode=0o700,exist_ok=True)
        require(self.root.is_dir(),'Invalid map progress directory')
        self.path=self.root/'observations.json'
        self.windows=tuple(windows)
        self.length=length
        self.session=uuid.uuid4().hex
        self.profile=dict(schema=SCHEMA,reference=dict(refs),length=length,
                          addresses=[hex(a) for a in windows],
                          sides={s:{k:sides[s][k] for k in ('model','hardware','version','state_hex','candidate_partitions')}
                                 for s in ('left','right')})
        self.rows={'left':{},'right':{}}
        if self.path.exists() or self.path.is_symlink():
            require(self.path.is_file() and not self.path.is_symlink() and self.path.stat().st_size<=MAX_BYTES,
                    'Invalid map progress file')
            envelope=json.loads(self.path.read_bytes())
            require(isinstance(envelope,dict) and set(envelope)=={'payload','sha256'},'Invalid map progress envelope')
            payload=envelope['payload']
            require(hashlib.sha256(canonical(payload)).hexdigest()==envelope['sha256'],'Map progress checksum mismatch')
            require(isinstance(payload,dict) and set(payload)=={'profile','rows'} and payload['profile']==self.profile,
                    'Map progress identity, firmware, state or layout changed')
            self.rows=payload['rows']
            require(isinstance(self.rows,dict) and set(self.rows)=={'left','right'},'Invalid map progress sides')
            for side,rows in self.rows.items():
                require(isinstance(rows,dict) and set(rows)<=set(self.profile['addresses']),'Invalid map progress address')
                for row in rows.values():
                    require(isinstance(row,dict) and set(row)=={'sha256','role','session'} and
                            digest_ok(row['sha256']) and row['role'] in ('agent','partner') and
                            isinstance(row['session'],str) and len(row['session'])==32 and
                            all(c in '0123456789abcdef' for c in row['session']),'Invalid map observation')

    def get(self,side,address):
        return self.rows[side].get(hex(address))

    def save(self,side,address,digest,role):
        require(side in self.rows and address in self.windows and digest_ok(digest) and role in ('agent','partner'),
                'Invalid map observation')
        previous=self.get(side,address)
        if previous is not None:
            require(previous['sha256']==digest,'Previously observed workspace digest changed; start a new map after review')
            return
        self.rows[side][hex(address)]=dict(sha256=digest,role=role,session=self.session)
        payload=dict(profile=self.profile,rows=self.rows)
        raw=canonical(dict(payload=payload,sha256=hashlib.sha256(canonical(payload)).hexdigest()))+b'\n'
        require(len(raw)<=MAX_BYTES,'Map progress too large')
        fd,tmp=tempfile.mkstemp(prefix='.map-',dir=self.root)
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
            os.replace(tmp,self.path)
            if hasattr(os,'O_DIRECTORY'):
                fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY)
                try: os.fsync(fd)
                finally: os.close(fd)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)

    @property
    def count(self):
        return sum(len(r) for r in self.rows.values())

    def snapshot(self):
        blank=hashlib.sha256(b'\xff'*self.length).hexdigest()
        sides={}
        sessions=set()
        for side in ('left','right'):
            rows=[]
            covered=0
            end=0
            for address in self.windows:
                row=self.get(side,address)
                if row is None: continue
                covered+=address+self.length-max(address,end)
                end=address+self.length
                sessions.add(row['session'])
                rows.append(dict(address=hex(address),length=self.length,sha256=row['sha256'],
                                 role_at_observation=row['role'],session=row['session'],
                                 repeat_matches=True,matches_erased_digest=row['sha256']==blank))
            sides[side]=dict(windows=rows,observed_bytes=covered,
                             all_observed_windows_match_erased_digest=bool(rows) and all(r['matches_erased_digest'] for r in rows))
        complete=self.count==2*len(self.windows)
        return dict(scope='historical_multi_session_digest_observations',
                    sides=sides,observed_windows=self.count,total_windows=2*len(self.windows),
                    window_count_per_side=len(self.windows),window_length=self.length,
                    covered_bytes_per_side=min(s['observed_bytes'] for s in sides.values()),
                    digest_coverage_complete=complete,
                    all_windows_match_erased_digest=complete and all(s['all_observed_windows_match_erased_digest'] for s in sides.values()),
                    all_windows_repeat_match=complete,observation_sessions=len(sessions),
                    current_session=self.session,current_session_final_binding_verified=False,
                    route_binding_verified=False,atomic_snapshot_verified=False,
                    live_freshness_verified=False,checkpoint_authenticity_verified=False,
                    workspace_independent_readback_verified=False,resume_verified=False,flash_allowed=False)
