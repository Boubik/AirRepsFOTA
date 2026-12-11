"""Offline diagnostic bundle integration and cross-session checks."""
import hashlib
from contextlib import nullcontext, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from airreps.airreps_fota import TWS_SEQUENCE, decode_query
from airreps.diagnostic_bundle import (FORMAT, FILES, capture, inspect, publish, validate_complete, main)
from airreps.diagnostic_compare import compare
from airreps.fota_info import new_report, summarize_queries, DEST_REQUEST, OBSERVED_PARTNER_FOUND
from airreps.telemetry import REQUEST, ACK, PARTNER_REQUEST, RELAY_ACK
from tests.test_sector_backup import fake, frame
from tests.test_hardware_trace import RESPONSES


def evidence():
    q={n:decode_query(n,bytes.fromhex(RESPONSES[n][-1])) for n in TWS_SEQUENCE}
    sides=tuple(q[k]['side'] for k in ('identity','identity_partner'))
    refs={'left':'1'*64,'right':'2'*64}
    info=dict(new_report(),information_complete=True,reference_binding_verified=True,
              phase='complete',reference_identity_sha256=refs,
              sides=summarize_queries(q,(sides,('31.6.505.23',)*2)),
              battery=dict(route_binding_verified=True,agent_side=sides[0],partner_side=sides[1],
                           role_0_percent_samples=[90,91],partner_role_0_percent_samples=[92,93]))
    timings={k:dict(count=1,minimum_ms=1,median_ms=2,maximum_ms=3)
             for k in ('initial_binding','destinations','battery_agent','binding_after_agent',
                       'battery_partner','binding_after_partner')}
    link=dict(observation_complete=True,phase='complete',flash_allowed=False,
              agent_side=sides[0],partner_side=sides[1],reference_identity_sha256=refs,
              requested_cycles=1,completed_cycles=1,
              cycles=[dict(index=1,destination_pattern_matches=True,agent_role_0_percent=90,
                           partner_role_0_percent=92)],operation_timing=timings)
    return dict(zip(FILES,(dict(queries=q,flash_allowed=False),info,link)))


def seal(root,reports,complete=True):
    root.mkdir()
    files={name:publish(root,name,reports[name]) for name in FILES}
    publish(root,'manifest.json',dict(format=FORMAT,complete=complete,
                                      error=None if complete else 'Test interruption',
                                      files=files,flash_allowed=False))


class BundleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    async def test_actual_read_only_fake_transport(self):
        c=fake()
        refs={side:hashlib.sha256(frame(0x14800,bool(i))[(22 if i else 14):]).hexdigest()
              for i,side in enumerate(('right','left'))}
        c.replies[DEST_REQUEST]=OBSERVED_PARTNER_FOUND
        c.replies[REQUEST]=ACK+bytes.fromhex('055d0500d60c00003f')
        c.replies[PARTNER_REQUEST]=RELAY_ACK+bytes.fromhex('055d0b00010d0507055b0300d60c00055d0d00010d0507055d0500d60c00004a')
        raw,info,link={},dict(new_report(),reconnects=0),{}
        await capture(c,.5,refs,self.root,raw,info,link,cycles=1)
        reports=dict(zip(FILES,(raw,info,link)))
        self.assertEqual(validate_complete(reports),refs)
        self.assertEqual(c.writes.count(REQUEST),3)
        self.assertEqual(c.writes.count(PARTNER_REQUEST),3)
        self.assertEqual(link['completed_cycles'],1)
        seal(self.root/'a',reports)
        self.assertTrue(inspect(self.root/'a')['manifest']['complete'])

    async def test_capture_failure_does_not_start_next_stage(self):
        raw,info,link={},new_report(),{}
        with patch('airreps.diagnostic_bundle.bind',new=AsyncMock(return_value=(('right','left'),('31.6.505.23',)*2))), \
             patch('airreps.diagnostic_bundle.collect',new=AsyncMock(side_effect=TimeoutError())), \
             patch('airreps.diagnostic_bundle.observe',new=AsyncMock()) as observation:
            with self.assertRaises(TimeoutError):
                await capture(None,1,{},self.root,raw,info,link)
            observation.assert_not_awaited()

    def test_complete_bundle_and_comparison(self):
        a,b=evidence(),evidence()
        b['link.json']['cycles'][0]['agent_role_0_percent']=80
        b['link.json']['operation_timing']['battery_agent']['median_ms']=3
        seal(self.root/'a',a)
        seal(self.root/'b',b)
        r=compare(self.root/'a',self.root/'b')
        self.assertFalse(r['agent_changed'])
        self.assertEqual(r['battery_route_observations']['agent']['after']['minimum'],80)
        self.assertEqual(r['operation_timing_comparison']['battery_agent']['median_delta_ms'],1)
        self.assertFalse(r['flash_allowed'])
        self.assertFalse(r['chronology_verified'])

    def test_partial_bundle_inspectable_not_comparable(self):
        a=evidence()
        seal(self.root/'a',a)
        seal(self.root/'b',{name:{} for name in FILES},complete=False)
        self.assertFalse(inspect(self.root/'b')['manifest']['complete'])
        with self.assertRaisesRegex(ValueError,'Two complete'):
            compare(self.root/'a',self.root/'b')

    def test_modified_file_and_unexpected_member_rejected(self):
        path=self.root/'a'
        seal(path,evidence())
        (path/'link.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'digest'):
            inspect(path)
        (path/'extra').touch()
        with self.assertRaisesRegex(ValueError,'contents'):
            inspect(path)

    def test_no_overwrite(self):
        path=self.root/'a'
        path.mkdir()
        publish(path,'probe.json',{'a':1})
        with self.assertRaises(FileExistsError):
            publish(path,'probe.json',{'a':2})
        self.assertEqual(json.loads((path/'probe.json').read_text()),{'a':1})

    def test_semantically_inconsistent_complete_bundle_rejected(self):
        for i,mutate in enumerate((
                lambda a:a['probe.json']['queries']['version'].update(version='wrong'),
                lambda a:a['info.json']['sides']['left'].update(state_hex='0000'),
                lambda a:a['link.json'].update(agent_side='left',partner_side='right'),
                lambda a:a['link.json']['cycles'][0].update(agent_role_0_percent=True),
                lambda a:a['link.json']['operation_timing']['battery_agent'].update(count=2))):
            a=evidence()
            mutate(a)
            path=self.root/str(i)
            seal(path,a)
            with self.assertRaises(ValueError):
                inspect(path)

    def test_different_reference_rejected(self):
        a,b=evidence(),evidence()
        for name in ('info.json','link.json'):
            b[name]['reference_identity_sha256']={'left':'3'*64,'right':'4'*64}
        seal(self.root/'a',a)
        seal(self.root/'b',b)
        with self.assertRaisesRegex(ValueError,'different reference'):
            compare(self.root/'a',self.root/'b')


    def test_role_swap_and_raw_state_change(self):
        import struct
        a,b=evidence(),evidence()
        old=b['probe.json']['queries']
        new={'build':old['build']}
        for name in ('identity','version','tws_partition','state'):
            direct=bytes.fromhex(old[name]['inner_hex'])
            partner=bytes.fromhex(old[name+'_partner']['inner_hex'])
            if name=='state':
                partner=partner[:-2]+b'\x00\x00'
            new[name]=decode_query(name,partner)
            relay=b'\x05\x5d'+struct.pack('<H',len(direct)+4)+b'\x01\x0d\x05\x07'+direct
            new[name+'_partner']=decode_query(name+'_partner',relay)
        b['probe.json']['queries']=new
        initial=(('left','right'),('31.6.505.23',)*2)
        b['info.json']['sides']=summarize_queries(new,initial)
        b['info.json']['battery'].update(agent_side='left',partner_side='right')
        b['link.json'].update(agent_side='left',partner_side='right')
        seal(self.root/'a',a)
        seal(self.root/'b',b)
        r=compare(self.root/'a',self.root/'b')
        self.assertTrue(r['agent_changed'])
        self.assertEqual(r['per_side_observed_changes']['left']['state_hex'],
                         dict(before='ffff',after='0000'))
        self.assertFalse(r['battery_route_observations']['agent']['routed_to_same_reported_side'])
        self.assertFalse(r['physical_battery_mapping_verified'])


    def test_cli_failure_seals_partial_reports(self):
        dest=self.root/'partial'
        async def fake_probe(address,timeout,attempts,verifier):
            await verifier(None,timeout)
        async def failed_capture(client,timeout,refs,backup_root,raw,info,link,**kwargs):
            raw['queries']={'partial':{'error':'Test'}}
            info['phase']='fota_queries'
            raise TimeoutError('Test interruption')
        with patch('sys.argv',['diagnostic-bundle',str(dest),'--out',str(self.root)]), \
             patch('airreps.diagnostic_bundle.reference',return_value={}), \
             patch('airreps.diagnostic_bundle.guard',return_value=nullcontext()), \
             patch('airreps.diagnostic_bundle.choose',new=AsyncMock(return_value='fake')), \
             patch('airreps.diagnostic_bundle.probe',side_effect=fake_probe), \
             patch('airreps.diagnostic_bundle.capture',side_effect=failed_capture), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(main(),1)
        r=inspect(dest)
        self.assertFalse(r['manifest']['complete'])
        self.assertIn('TimeoutError',r['manifest']['error'])
        self.assertEqual(r['reports']['info.json']['phase'],'fota_queries')
        self.assertIn('partial',r['reports']['probe.json']['queries'])
        self.assertFalse(r['flash_allowed'])
