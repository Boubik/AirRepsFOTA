import unittest

from airreps.bullsuper_factory import verify_methods,verify_offer_sites
from airreps.bullsuper_queue import PINS,OFFER_SITES,PHASES,queue,interruption,exercise
from airreps.fota_plan import queue as legacy_queue


class BullSuperQueueTests(unittest.TestCase):
    def test_transfer_differs_from_legacy(self):
        q=queue('transfer','left')
        self.assertEqual(len(q),26)
        self.assertEqual([(r['role'],r['stage']) for r in q[:3]],
                         [('partner','available_destinations'),('partner','battery'),('agent','battery')])
        self.assertEqual([(r['role'],r['stage']) for r in q[-2:]],
                         [('agent','query_state'),('partner','query_state')])
        self.assertNotIn('commit',[r['stage'] for r in q])
        self.assertNotIn('stop',[r['stage'] for r in q])
        self.assertEqual(len(legacy_queue('left')),30)
        self.assertEqual(len(queue('transfer','left',background=True)),28)

    def test_filesystem_has_separate_comparison(self):
        q=queue('filesystem','right')
        self.assertEqual(len(q),24)
        self.assertEqual(q[0]['role'],'agent')
        self.assertEqual([r['role'] for r in q if r['stage']=='compare_filesystem'],['agent','partner'])
        self.assertNotIn('check_integrity',[r['stage'] for r in q])
        self.assertNotIn('start_transaction',[r['stage'] for r in q])
        self.assertEqual(len(queue('filesystem','right',background=True)),26)

    def test_commit_and_reset_distinct_nominal_queues(self):
        for phase,expected in (
            ('commit',['battery','battery','check_integrity','check_integrity','commit','commit']),
            ('reset',['battery','battery','start_transaction','start_transaction','detach_reset','detach_reset'])):
            q=queue(phase,'right')
            self.assertEqual([r['stage'] for r in q],expected)
            self.assertEqual([r['role'] for r in q],['partner','agent']*3)
            self.assertEqual(q,queue(phase,'right',background=True))

    def test_physical_side_is_hypothetical(self):
        for phase in PHASES:
            a,b=queue(phase,'left'),queue(phase,'right')
            self.assertEqual(len(a),len(b))
            for i,(x,y) in enumerate(zip(a,b),1):
                self.assertEqual(x['index'],i)
                self.assertNotEqual(x['side'],y['side'])
                self.assertEqual({k:v for k,v in x.items() if k!='side'},
                                 {k:v for k,v in y.items() if k!='side'})

    def test_queue_source_offsets_and_hash_pins(self):
        rows=[]
        for sig,h in PINS.items():
            rows.append(dict(signature=sig,instruction_sha256=h,
                invoke_references=[dict(target='Ljava/util/Queue;->offer(Ljava/lang/Object;)Z',
                                        code_unit_offset=i) for i in OFFER_SITES.get(sig,())]))
        self.assertEqual(verify_methods(rows,pins=PINS),15)
        self.assertEqual(verify_offer_sites(rows,OFFER_SITES),61)
        for phase in PHASES:
            for r in queue(phase,'left',background=True):
                self.assertIn(r['offer_code_unit_offset'],OFFER_SITES[r['source_method']])
        rows[0]['invoke_references'][0]['code_unit_offset']+=1
        with self.assertRaisesRegex(ValueError,'Queue.offer'):
            verify_offer_sites(rows,OFFER_SITES)

    def test_interruption_before_and_during_commit(self):
        a=interruption('commit','left',completed=4,in_flight=False)
        self.assertFalse(a['activation_or_reset_outcome_unresolved'])
        self.assertEqual(a['possible_effect_sides_in_this_phase'],['left','right'])
        b=interruption('commit','left',completed=4,in_flight=True)
        self.assertTrue(b['activation_or_reset_outcome_unresolved'])
        self.assertEqual(b['possible_effect_sides_in_this_phase'],['left','right'])
        c=interruption('commit','left',completed=6,in_flight=False)
        self.assertEqual(c['possible_effect_sides_in_this_phase'],['left','right'])
        self.assertTrue(c['activation_or_reset_outcome_unresolved'])

    def test_full_matrix_never_authorizes_recovery(self):
        self.assertEqual(exercise()['synthetic_prefix_cases'],528)
        self.assertEqual(exercise()['activation_or_reset_unresolved_cases'],32)
        for phase in PHASES:
            for n in range(len(queue(phase,'left'))+1):
                r=interruption(phase,'left',completed=n,in_flight=False)
                for k in ('device_effects_verified','automatic_retry_allowed','resume_verified',
                          'recovery_verified','flash_allowed'):
                    self.assertFalse(r[k])
                self.assertTrue(r['prior_phase_effects_unknown'])

    def test_invalid_context(self):
        for phase,agent in (('unknown','left'),('transfer','agent')):
            with self.assertRaises(ValueError):
                queue(phase,agent)
        for n,pending in ((-1,False),(7,False),(6,True),(True,False),(1,1)):
            with self.assertRaises(ValueError):
                interruption('commit','left',completed=n,in_flight=pending)
