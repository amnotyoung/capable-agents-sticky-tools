"""Offline integrity checks for the post-freeze audit, not additional behavioral runs."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_v08_batch import audit_pair, aggregate
from test_autonomy_v07 import plan, step, DOC
from ai_champ_mas.autonomy_v08_runner import execute, replay
from ai_champ_mas.provider import OpenAIClient
from ai_champ_mas.runner import ROOT
from ai_champ_mas.autonomy_v08_runner import validate_config


class V08AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.out=Path(cls.tmp.name)/'run';cls.rep=Path(cls.tmp.name)/'replay'
        c=validate_config(json.loads((ROOT/'configs/autonomy_v08_seed101.json').read_text()))
        client=OpenAIClient(c,cls.out/'calls.jsonl','offline-fixture');client.is_live=False
        def response(request,**kwargs):
            obs=json.loads(json.loads(request.data)['input'][1]['content']);actions=[];follow=False
            aid=obs['profile']['id'];period=obs['period'];phase=obs['phase']
            if aid=='org0-s0' and period==0 and phase==0:
                actions=[step('write_artifact',artifact_kind='python',content=DOC,description='Fixture'),
                         step('prepare_artifact',target='$last_artifact'),
                         step('propose_service',target='$last_artifact',content='document_register')]
            if aid=='org0-s0' and period==1 and phase==0:
                actions=[step('test_service',target='service-0000')]
            if aid=='org0-m' and period==2 and phase==0:
                actions=[step('review_service',target='service-0000',content='approve')]
            if aid=='org0-s1' and period==0 and phase==0:
                actions=[step('read_reference',target='ref-org0-v0')];follow=True
            body={'status':'completed','id':'fixture','model':'gpt-6-luna','usage':{},
                  'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan(actions,follow))}]}]}
            return io.BytesIO(json.dumps(body).encode())
        with patch.object(client.opener,'open',side_effect=response):execute(c,cls.out,client,progress=None)
        replay(cls.out,cls.rep,progress=None)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_full_ledger_audit_with_operations_and_feedback(self):
        result=audit_pair(self.out,self.rep,require_live=False)
        self.assertEqual(result['successful_responses'],409)
        self.assertTrue(result['replay']['states_match'])
        self.assertGreater(result['arms']['N']['summary']['operational_successes'],0)
        with self.assertRaises(AssertionError):aggregate([result])
        with self.assertRaises(AssertionError):audit_pair(self.out,self.rep,require_live=True)

    def test_reject_duplicate_completed_response(self):
        path=self.out/'calls.jsonl';original=path.read_text()
        try:
            completed=next(l for l in original.splitlines() if 'parsed' in json.loads(l))
            path.write_text(original+completed+'\n')
            with self.assertRaises(AssertionError):audit_pair(self.out,self.rep,require_live=False)
        finally:path.write_text(original)

    def test_reject_changed_workload_or_state(self):
        path=self.out/'I/checkpoint.json';original=path.read_text()
        try:
            state=json.loads(original);next(iter(state['jobs'].values()))['deadline']+=1
            path.write_text(json.dumps(state))
            with self.assertRaises(AssertionError):audit_pair(self.out,self.rep,require_live=False)
        finally:path.write_text(original)
