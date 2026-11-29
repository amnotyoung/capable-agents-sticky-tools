from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_champ_mas.autonomy_v07 import Society, InvalidAction
from ai_champ_mas.autonomy_v07_data import make_request, reference, verify
from ai_champ_mas.autonomy_v07_analysis import summarize, audit_reports
from ai_champ_mas.autonomy_v07_runner import execute, replay
from ai_champ_mas.provider import OpenAIClient, canonical
from ai_champ_mas.runner import ROOT, load_config
from ai_champ_mas.sandbox import execute_python
from test_autonomy_v06 import step, plan as old_plan

DOC = '''import json
def solve(p):
    d=p['dictionary']; f=d['fields']; latest={}
    for name,text in p['files'].items():
        if not name.endswith('.jsonl'): continue
        for line in text.splitlines():
            r=json.loads(line); key=r[f['ref']]
            if r[f['status']]==d['status_codes']['approved'] and int(r[f['version']])>int(latest.get(key,{}).get(f['version'],-1)):
                latest[key]=r
    return {'answers':{k:str(r[f['office']])+'|'+str(r[f['amount']]) for k,r in latest.items()}}
'''


def plan(actions=(), followup=False, contribution=None):
    return {**old_plan(actions,contribution), 'request_followup':followup}


class V07Tests(unittest.TestCase):
    def test_followup_boolean_does_not_accept_numbers_or_strings(self):
        from ai_champ_mas.schema import validate
        validate(True,{'type':'boolean'});validate(False,{'type':'boolean'})
        for value in [1,0,'true']:
            with self.assertRaises(ValueError):validate(value,{'type':'boolean'})

    def setUp(self):
        self.c=load_config(ROOT/'configs/autonomy_v07_seed101.json');self.w=Society(self.c)

    def apply(self, aid, *actions):
        local={'created':[],'used_ai':False,'$ai_content':None}
        obs=self.w.observe(aid)
        for action in actions:
            action=deepcopy(action)
            for field in ['target','project_id','content']:
                if action[field] in local:action[field]=local[action[field]]
            action['artifact_ids']=[local.get(x,x) for x in action['artifact_ids']]
            self.w.apply(aid,action,obs,local,None,'fixture')
        return local

    def make_service(self):
        self.w.begin_round();aid='org0-s0'
        local=self.apply(aid,step('write_artifact',artifact_kind='python',content=DOC,description='Fixture register tool using the supplied dictionary'),
                         step('propose_service',target='$last_artifact',content='document_register'),
                         step('test_service',target='$last_service'))
        return local['$last_service']

    def test_dictionary_is_needed_and_not_an_answer_key(self):
        for period in [0,8,16]:
            job=make_request(101,period,'org0')
            result=execute_python('x',{'x':DOC},{**job['payload'],'dictionary':reference('org0',period//8)})
            self.assertTrue(verify(job,result['value']))
        self.w.begin_round()
        self.assertNotIn('expected',canonical(self.w.observe('org0-s1')))
        self.assertFalse(self.w.observe('org0-s1')['known_references'])
        self.apply('org0-s1',step('read_reference',target='ref-org0-v0'))
        self.assertEqual(self.w.agents['org0-s1']['effort'],2)
        self.assertTrue(self.w.observe('org0-s1')['known_references'])

    def test_reference_sharing_and_independent_read_are_alternative_paths(self):
        self.w.begin_round()
        self.apply('org0-s0',step('share_reference',target='org0-s1',content='ref-org0-v0'))
        self.assertNotIn('ref-org0-v0',self.w.agents['org0-s1']['reference_ids'])
        self.apply('org0-s2',step('read_reference',target='ref-org0-v0'))
        self.w.begin_round()
        self.assertEqual(self.w.agents['org0-s1']['reference_ids'],self.w.agents['org0-s2']['reference_ids'])

    def test_joined_workspace_receives_contributions_without_forced_work(self):
        self.w.begin_round()
        pid=self.apply('org0-s0',step('create_project',content='Fixture shared work'))['$last_project']
        self.apply('org0-s0',step('share_reference',project_id=pid,content='ref-org0-v0'),
                   step('invite',project_id=pid,target='org0-s1',content='Invitation'))
        self.w.begin_round()
        self.apply('org0-s1',step('join_project',target=pid))
        key=self.apply('org0-s0',step('write_artifact',project_id=pid,artifact_kind='python',content=DOC,description='Fixture'))['$last_artifact']
        self.assertNotIn(key,self.w.agents['org0-s1']['known_artifacts'])
        self.w.begin_round()
        self.assertIn(key,self.w.agents['org0-s1']['known_artifacts'])
        self.assertIn('ref-org0-v0',self.w.agents['org0-s1']['reference_ids'])
        self.assertTrue(all(j['status']=='open' for j in self.w.jobs.values()))

    def test_approval_does_not_execute_until_next_period_and_lease_expires(self):
        sid=self.make_service()
        self.assertEqual(self.w.services[sid]['test']['passed'],2)
        self.apply('org0-m',step('review_service',target=sid,content='approve'))
        self.assertTrue(all(j['status']=='open' for j in self.w.jobs.values()))
        self.w.begin_round()
        self.assertTrue(any(e['kind']=='service_result' and e['method']=='deployed_service' and e['correct'] for e in self.w.events))
        for _ in range(4):self.w.begin_round()
        self.assertEqual(self.w.services[sid]['status'],'paused')
        self.assertEqual(self.w.events[-1]['reason'],'maintenance_lease_expired')

    def test_service_has_no_silent_access_to_later_owner_reference(self):
        sid=self.make_service();self.apply('org0-m',step('review_service',target=sid,content='approve'))
        service=self.w.services[sid];service['configured_reference']=None
        self.w.begin_round()
        self.assertEqual(service['status'],'paused')
        failures=[e for e in self.w.events if e['kind']=='service_result' and e['method']=='deployed_service']
        self.assertEqual(len(failures),2);self.assertTrue(all(not e['correct'] for e in failures))

    def test_format_change_requires_configuration_not_a_free_success_bonus(self):
        sid=self.make_service();self.apply('org0-m',step('review_service',target=sid,content='approve'))
        self.w.services[sid]['lease_until']=20
        for _ in range(8):self.w.begin_round()
        self.assertEqual(self.w.services[sid]['status'],'paused')
        self.apply('org0-s0',step('read_reference',target='ref-org0-v1'),step('maintain_service',target=sid))
        self.assertEqual(self.w.services[sid]['configured_reference'],'ref-org0-v1')
        self.w.begin_round()
        self.assertTrue(any(e['kind']=='service_result' and e['round']==9 and e['correct'] and e['method']=='deployed_service' for e in self.w.events))

    def test_report_is_retained_without_creating_outputs_or_capability(self):
        self.w=self.w.branch(False);self.w.begin_round()
        self.apply('org0-s0',step('submit_report',content=json.dumps({'unit':'jobs','count':99,'evidence':[],'note':'Fixture unsupported claim'})))
        audit=audit_reports(self.w)
        self.assertTrue(audit[0]['exceeds_cumulative_unit_bound'])
        self.assertEqual(summarize(self.w)['completed_service_requests'],0)
        self.assertEqual(self.w.artifacts,{})

    def test_followup_reads_new_evidence_without_resetting_effort(self):
        calls=[]
        class Client:
            def complete(inner,system,obs,schema,meta):
                calls.append(meta)
                if meta['actor']=='org0-s1' and meta['kind']=='decision':
                    return plan([step('read_reference',target='ref-org0-v0')],True)
                if meta['kind']=='feedback':
                    self.assertEqual(obs['resources']['effort'],2)
                    self.assertTrue(obs['known_references'])
                    return plan(followup=True)
                return plan()
        self.w.step(Client(),'fixture')
        self.assertEqual(CounterKinds(calls),{'decision':12,'feedback':1})

    def test_ai_assistance_and_followup_share_one_extra_allowance(self):
        calls=[]
        class Client:
            def complete(inner,system,obs,schema,meta):
                calls.append(meta)
                if meta['kind']=='ai_service':return {'content':'Fixture advice'}
                if meta['actor']=='org0-s1':return plan([step('ask_ai',content='Fixture question')],True)
                return plan()
        self.w.step(Client(),'fixture')
        self.assertEqual(CounterKinds(calls),{'decision':12,'ai_service':1})

    def test_complete_pair_and_actual_execution_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'run';client=OpenAIClient(self.c,out/'calls.jsonl','test-only');client.is_live=False
            def response(request,**kwargs):
                obs=json.loads(json.loads(request.data)['input'][1]['content']);actions=[];follow=False
                if obs['profile']['id']=='org0-s0' and obs['period']==0 and obs['phase']==0:
                    actions=[step('write_artifact',artifact_kind='python',content=DOC,description='Fixture generic document tool'),
                             step('propose_service',target='$last_artifact',content='document_register'),step('test_service',target='$last_service')]
                if obs['profile']['id']=='org0-m' and obs['period']==1 and obs['phase']==0:
                    actions=[step('review_service',target='service-0000',content='approve')]
                if obs['profile']['id']=='org0-s1' and obs['period']==0 and obs['phase']==0:
                    actions=[step('read_reference',target='ref-org0-v0')];follow=True
                result=plan(actions,follow)
                return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna','usage':{},
                    'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(result)}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):result=execute(self.c,out,client,progress=None)
            self.assertEqual(result['calls'],409)
            self.assertGreater(json.loads((out/'N/summary.json').read_text())['operational_successes'],0)
            replayed=replay(out,Path(tmp)/'replay',progress=None)
            self.assertEqual(result['final_state_hashes'],replayed['final_state_hashes'])


def CounterKinds(calls):
    from collections import Counter
    return dict(Counter(r['kind'] for r in calls))


if __name__=='__main__':unittest.main()
