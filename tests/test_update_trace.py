import unittest
from airreps.update_trace import analyze
from airreps import modern_control as control,modern_response as response
from airreps.fota_codec import encode_page
from airreps.workspace_status import START


def record(direction,raw):
    return dict(direction=direction,hex=raw.hex())


class UpdateTraceTests(unittest.TestCase):
    def test_known_fixture_matches_not_device_effect(self):
        records=[]
        for partner in (False,True):
            for stage,raw,address in (
                ('erase',response.erase_request(START,partner=partner),START),
                ('program',encode_page(START,b'x'*256,partner=partner),START),
                ('check_integrity',control.encode('check_integrity',partner=partner),None),
                ('commit',control.encode('commit',partner=partner),None)):
                records.append(record('tx',raw))
                for f in response.synthetic_reply(stage,partner=partner,address=address):
                    records.append(record('rx',f))
        r=analyze(records)
        self.assertEqual(len(r['exchanges']),8)
        self.assertTrue(all(x['outcome']=='zero_status_fixture_match' for x in r['exchanges']))
        self.assertFalse(r['device_effect_verified'])
        self.assertFalse(r['activation_verified'])
        self.assertFalse(r['flash_allowed'])

    def test_wrong_address_missing_ack_nonzero_and_overlap(self):
        raw=encode_page(START,b'x'*256,partner=True)
        bad=response.synthetic_reply('program',partner=True,address=START+256)
        r=analyze([record('tx',raw),*(record('rx',f) for f in bad)])
        self.assertEqual(r['exchanges'][0]['outcome'],'response_profile_mismatch')
        good=response.synthetic_reply('program',partner=True,address=START)
        r=analyze([record('tx',raw),record('rx',good[-1])])
        self.assertEqual(r['exchanges'][0]['outcome'],'response_profile_mismatch')
        commit=control.encode('commit')
        r=analyze([record('tx',commit),record('rx',response.synthetic_reply('commit',status=0x15)[0])])
        self.assertEqual(r['exchanges'][0]['outcome'],'nonzero_status_review')
        self.assertEqual(r['exchanges'][0]['detail'],'battery_low')
        r=analyze([record('tx',commit),record('tx',commit),record('rx',response.synthetic_reply('commit')[0])])
        self.assertEqual([x['outcome'] for x in r['exchanges']],
                         ['overlapping_request','response_after_overlapping_request'])

    def test_reset_and_missing_reply_are_not_confirmation(self):
        r=analyze([record('tx',control.encode('detach_reset'))])
        self.assertEqual(r['exchanges'][0]['outcome'],'reset_effect_unknown')
        r=analyze([record('tx',control.encode('commit'))])
        self.assertEqual(r['exchanges'][0]['outcome'],'missing_response')
        self.assertFalse(r['automatic_retry_allowed'])

    def test_candidate_payload_coverage_and_wrong_route(self):
        from airreps.update_trace import compare_candidate
        packages={'left':b'L'*256,'right':b'R'*256}
        records=[]
        for partner,data in ((False,b'R'*256),(True,b'L'*256)):
            records.append(record('tx',encode_page(START,data,partner=partner)))
            records.extend(record('rx',f) for f in response.synthetic_reply('program',partner=partner,address=START))
        report=analyze(records)
        result=compare_candidate(report,packages,'right')
        for side in packages:
            r=result['sides'][side]
            self.assertEqual(r['matching_nonblank_pages'],1)
            self.assertEqual(r['matching_nonblank_pages_with_zero_fixture_reply'],1)
            self.assertTrue(r['all_nonblank_payloads_with_zero_fixture_reply'])
            self.assertFalse(r['device_contents_verified'])
        self.assertFalse(result['physical_route_mapping_verified'])
        self.assertFalse(result['flash_allowed'])
        wrong=compare_candidate(report,packages,'left')
        self.assertTrue(all(len(r['mismatches'])==1 for r in wrong['sides'].values()))

    def test_duplicate_missing_ack_and_wrong_payload(self):
        from airreps.update_trace import compare_candidate
        packages={'left':b'L'*512,'right':b'R'*512}
        records=[]
        for address,data in ((START,b'R'*256),(START,b'R'*256),(START+256,b'X'*256)):
            records.append(record('tx',encode_page(address,data)))
            records.append(record('rx',response.synthetic_reply('program',address=address)[0]))
        records.append(record('tx',encode_page(START,b'L'*256,partner=True)))
        r=compare_candidate(analyze(records),packages,'right')['sides']
        self.assertEqual(r['right']['duplicate_request_count'],1)
        self.assertEqual(r['right']['missing_nonblank_pages'],1)
        self.assertEqual(len(r['right']['mismatches']),1)
        self.assertFalse(r['right']['all_nonblank_payloads_observed'])
        self.assertEqual(r['left']['matching_nonblank_pages'],1)
        self.assertEqual(r['left']['matching_nonblank_pages_with_zero_fixture_reply'],0)
        self.assertEqual(r['left']['missing_nonblank_pages'],1)
