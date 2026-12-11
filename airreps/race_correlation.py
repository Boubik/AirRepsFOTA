"""Offline conservative correlation of known diagnostic request/reply profiles.

Only one outstanding request is modeled. Unsolicited, duplicate or ambiguous
frames are never treated as successful FOTA transaction evidence. No transport.
"""
from airreps.airreps_fota import QUERIES, decode_query
from airreps.fota_info import DEST_REQUEST, decode_destinations
from airreps.telemetry import REQUEST, PARTNER_REQUEST, decode_battery
from airreps.race_capture import classify


class Correlator:
    def __init__(self):
        self.pending=None
        self.results=[]
        self.unmatched=0
        self.ambiguous=False

    def finish(self, outcome, index=None):
        p=self.pending
        self.results.append(dict(request_frame=p['index'],response_frame=index,
                                 name=p['name'],route=p['route'],outcome=outcome,
                                 relay_ack_seen=p['relay_ack'],inner_ack_seen=p['inner_ack']))
        self.pending=None

    def feed(self,raw,direction,index):
        r=classify(raw,direction)
        if direction=='tx':
            if self.pending is not None:
                self.finish('overlapping_request')
                self.ambiguous=True
            name=next((n for n,q in QUERIES.items() if q==raw),None)
            if name not in ('build','identity','identity_partner','version','version_partner',
                            'tws_partition','tws_partition_partner','state','state_partner'):
                name=None
            if raw==DEST_REQUEST:
                name='destinations'
            elif raw in (REQUEST,PARTNER_REQUEST):
                name='battery_role_0'
            self.pending=dict(index=index,name=name or r['name'],supported=name is not None,
                              route=r['route'],cid=r['command_id'],relay_ack=False,inner_ack=False)
            if not name:
                self.finish('unsupported_profile')
                self.ambiguous=True
            return
        p=self.pending
        if p is None:
            self.unmatched+=1
            self.ambiguous=True
            return
        if r['name']=='relay_ack':
            if p['route']!='relay' or p['relay_ack']:
                self.finish('ambiguous_relay_ack',index)
                self.ambiguous=True
            elif r['status_byte']!=0:
                self.finish('relay_rejected',index)
            else:
                p['relay_ack']=True
            return
        if r['route']!=p['route'] or r['command_id']!=p['cid']:
            self.unmatched+=1
            self.finish('unexpected_response',index)
            self.ambiguous=True
            return
        if p['route']=='relay' and not p['relay_ack']:
            self.finish('missing_relay_ack',index)
            self.ambiguous=True
            return
        inner=raw[8:] if p['route']=='relay' else raw
        try:
            if p['name']=='battery_role_0':
                if inner==bytes.fromhex('055b0300d60c00') and not p['inner_ack']:
                    p['inner_ack']=True
                    return
                if not p['inner_ack']:
                    raise ValueError('Missing battery ACK')
                decode_battery(inner)
            elif p['name']=='destinations':
                decode_destinations(raw)
            else:
                decode_query(p['name'],raw)
        except ValueError:
            self.finish('response_profile_rejected',index)
            self.ambiguous=True
            return
        self.finish('matching_diagnostic_profile',index)

    def report(self,complete=True):
        if self.pending is not None:
            self.finish('missing_response')
            self.ambiguous=True
        return dict(model='single_outstanding_known_diagnostic_only',
                    requests=self.results,unmatched_response_frames=self.unmatched,
                    matching_profiles=sum(r['outcome']=='matching_diagnostic_profile' for r in self.results),
                    ambiguity_detected=self.ambiguous or not complete,
                    all_requests_match_profiles=bool(self.results) and complete and not self.ambiguous
                        and all(r['outcome']=='matching_diagnostic_profile' for r in self.results),
                    request_reply_pairing_verified=False,live_transaction_verified=False,
                    flash_allowed=False)
