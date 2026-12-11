"""Probe CLI preserves partial evidence but must signal a failed collection."""
import io
import json
import unittest
from contextlib import redirect_stdout,redirect_stderr
from unittest.mock import AsyncMock,patch

from airreps.airreps_fota import complete_probe,main,probe,BUILD_QUERY,SDK_QUERY,TWS_SEQUENCE
from tests.test_v03 import FakeClient
import sys
import types


class ProbeCompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_collection_report(self):
        c=FakeClient()
        del c.replies[SDK_QUERY]
        class Conn:
            def __init__(self,*args,**kwargs): pass
            async def __aenter__(self): return c
            async def __aexit__(self,*args): pass
        class Scan:
            @staticmethod
            async def discover(**kwargs):
                return [types.SimpleNamespace(address='abc',name='cc ultra')]
        with patch.dict(sys.modules,{'bleak':types.SimpleNamespace(BleakClient=Conn,BleakScanner=Scan)}):
            r=await probe('abc',inventory=True,reply_timeout=.01,attempts=1)
        self.assertFalse(r['probe_complete'])
        self.assertIn('error',r['queries']['sdk'])
        self.assertEqual(c.writes,[BUILD_QUERY,SDK_QUERY])
        self.assertFalse(r['flash_allowed'])


class ProbeCliTests(unittest.TestCase):
    def test_complete_requires_exact_set_and_no_errors(self):
        good={n:{} for n in TWS_SEQUENCE}
        self.assertTrue(complete_probe(good,TWS_SEQUENCE))
        for bad in ({},dict(good,extra={}),dict(good,state={'error':'failed'}),
                    dict(good,state=None)):
            self.assertFalse(complete_probe(bad,TWS_SEQUENCE))

    def test_cli_returns_nonzero_preserves_json(self):
        r=dict(probe_complete=False,queries={'build':{},'identity':{'error':'timeout'}},
               flash_allowed=False)
        with patch('sys.argv',['airreps','probe','--address','abc','--tws']), \
             patch('airreps.airreps_fota.probe',new=AsyncMock(return_value=r)), \
             redirect_stdout(io.StringIO()) as out,redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(),1)
        self.assertEqual(json.loads(out.getvalue()),r)
        self.assertIn('Incomplete diagnostic probe',err.getvalue())

    def test_cli_complete_success(self):
        r=dict(probe_complete=True,queries={n:{} for n in TWS_SEQUENCE},flash_allowed=False)
        with patch('sys.argv',['airreps','probe','--address','abc','--tws']), \
             patch('airreps.airreps_fota.probe',new=AsyncMock(return_value=r)), \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(),0)
        self.assertEqual(json.loads(out.getvalue()),r)
