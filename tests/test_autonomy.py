"""Real OS execution for tool checks; scripted model fixtures are not research results."""
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_champ_mas.autonomy import Society,PROMPT
from ai_champ_mas.autonomy_data import make_request,verify
from ai_champ_mas.autonomy_runner import execute,preflight,replay
from ai_champ_mas.autonomy_schema import PLAN
from ai_champ_mas.provider import OpenAIClient
from ai_champ_mas.runner import ROOT,load_config
from ai_champ_mas.sandbox import execute_python


def step(op='wait',**fields):
    value={'operation':op,'target':None,'project_id':None,'artifact_ids':[],'content':'','artifact_kind':None,'scope':None}
    value.update(fields);return value


def plan(actions=()):
    return {'project_state':dict.fromkeys(['problem','objective','working_hypothesis','next_checkpoint','collaboration_needs'],'test fixture'),
            'plan':list(actions),'brief_reason':'test fixture','memory_note':'test fixture'}


DOC_CODE='''import json
def solve(payload):
    latest = {}
    for text in payload['files'].values():
        for line in text.splitlines():
            row=json.loads(line)
            if row['status']=='approved' and (row['ref'] not in latest or row['version']>latest[row['ref']]['version']):
                latest[row['ref']]=row
    return {'answers': {k: str(v['office'])+'|'+str(v['amount']) for k,v in latest.items()}}
'''


class SandboxTests(unittest.TestCase):
    def test_general_python_and_imports_execute(self):
        result=execute_python('a',{'a':'import json, math\ndef solve(p):\n    return {"n":sum(x*x for x in p)}'},[2,3])
        self.assertEqual(result['value'],{'n':13})

    def test_os_blocks_host_file_contents_even_via_allowed_io(self):
        with tempfile.TemporaryDirectory() as d:
            canary=Path(d)/'private.txt';canary.write_text('not-for-artifacts')
            result=execute_python('a',{'a':'import io\ndef solve(p):\n    return io.open(p).read()'},str(canary))
            self.assertFalse(result['ok']);self.assertIn('PermissionError',result['error'])

    def test_imports_private_access_and_network_surface_blocked(self):
        for code in ['import os\ndef solve(p): return os.environ','import socket\ndef solve(p): return 1',
                     'def solve(p): return p.__class__']:
            self.assertFalse(execute_python('a',{'a':code},{})['ok'])

    def test_stdout_cannot_spoof_protocol(self):
        result=execute_python('a',{'a':'def solve(p):\n    print("{fake}")\n    return {"x": 1}'},{})
        self.assertTrue(result['ok']);self.assertEqual(result['value'],{'x':1})

    def test_execution_traces_real_dependencies(self):
        result=execute_python('b',{'a':'def solve(p): return p+1','b':'def solve(p): return use_artifact("a",p)*2'},3)
        self.assertEqual(result['value'],8);self.assertEqual(result['executed'],['b','a'])

    def test_unused_invalid_parent_does_not_break_repaired_child(self):
        result=execute_python('child',{'parent':'not valid python!','child':'def solve(p): return 2'},{})
        self.assertTrue(result['ok']);self.assertEqual(result['executed'],['child'])

    def test_cycles_and_infinite_loops_are_bounded(self):
        result=execute_python('a',{'a':'def solve(p): return use_artifact("a",p)'},{})
        self.assertFalse(result['ok'])
        result=execute_python('a',{'a':'def solve(p):\n    while True: pass'},{})
        self.assertFalse(result['ok'])

    def test_synthetic_verifier_not_a_title_or_label(self):
        job=make_request(41,0,'org0');result=execute_python('a',{'a':DOC_CODE},job['payload'])
        self.assertTrue(verify(job,result['value']))
        self.assertFalse(verify(job,{'answers':{'claim':'perfect'}}))


class SocietyTests(unittest.TestCase):
    def setUp(self):self.c=load_config(ROOT/'configs/autonomy_v05.json');self.w=Society(self.c)

    def apply(self,aid,*steps):
        obs=self.w.observe(aid);local={'created':[],'used_ai':False,'$ai_content':None}
        for s in steps:self.w.apply(aid,s,obs,local,None,'test')
        return local

    def test_counts_no_extra_reviewer_and_shared_initial_history(self):
        self.assertEqual(len(self.w.agents),12)
        self.assertEqual(preflight(self.c)['maximum_model_calls'],624)
        n,i=self.w.branch(False),self.w.branch(True)
        self.assertEqual(n.agents,i.agents);self.assertEqual(n.jobs,i.jobs)
        i.agents[i.alumni[0]]['notes'].append({'text':'private'})
        self.assertNotEqual(n.agents,i.agents)

    def test_demand_belongs_to_org_and_payloads_need_inspection(self):
        self.w.begin_round();obs=self.w.observe('org0-s0')
        self.assertFalse(obs['inspected_payloads']);self.assertNotIn('expected',json.dumps(obs))
        self.assertTrue(all(j['org']=='org0' for j in obs['organization_queue']))
        self.apply('org0-s0',step('inspect',target=obs['organization_queue'][0]['id']))
        self.assertEqual(len(self.w.observe('org0-s0')['inspected_payloads']),1)

    def test_course_duty_uses_existing_budget_and_can_be_missed(self):
        self.w=self.w.branch(True);self.w.begin_round();aid=self.w.nominees[0]
        self.assertEqual(self.w.agents[aid]['reserved'],2)
        self.apply(aid,step('attend_training'))
        self.assertEqual(self.w.agents[aid]['effort'],2)
        self.w.end_round();self.w.begin_round()
        self.assertEqual(self.w.agents[aid]['sessions'],[0])
        self.assertTrue(any(e['kind']=='course_duty_missed' for e in self.w.events))

    def test_local_projects_and_membership_require_acceptance(self):
        self.w.begin_round();local=self.apply('org0-s0',step('create_project',content='My chosen project'))
        project=local['$last_project']
        self.apply('org0-s0',step('invite',target='org0-s1',project_id=project,content='join?'))
        self.assertNotIn('org0-s1',self.w.projects[project]['members'])
        self.w.begin_round();self.apply('org0-s1',step('join_project',target=project))
        self.assertIn('org0-s1',self.w.projects[project]['members'])

    def test_program_code_actually_completes_work(self):
        self.w.begin_round();aid='org0-s0';job='job-org0-000'
        local=self.apply(aid,step('inspect',target=job),step('write_artifact',artifact_kind='python',content=DOC_CODE))
        key=local['$last_artifact']
        self.apply(aid,step('run_artifact',target=job,artifact_ids=[key]))
        self.assertEqual(self.w.jobs[job]['status'],'completed')
        self.assertTrue(any(e['kind']=='code_execution' and e['result']['ok'] for e in self.w.events))

    def test_bad_code_does_not_complete_job(self):
        self.w.begin_round();aid='org0-s0';job='job-org0-000'
        local=self.apply(aid,step('inspect',target=job),step('write_artifact',artifact_kind='python',content='def solve(p): return {"answers":{}}'))
        self.apply(aid,step('run_artifact',target=job,artifact_ids=[local['$last_artifact']]))
        self.assertEqual(self.w.jobs[job]['status'],'open')

    def test_independent_identical_code_is_not_false_reuse(self):
        self.w.begin_round()
        first=self.apply('org0-s0',step('write_artifact',artifact_kind='python',content=DOC_CODE))['$last_artifact']
        second=self.apply('org1-s1',step('write_artifact',artifact_kind='python',content=DOC_CODE))['$last_artifact']
        self.assertNotEqual(first,second)
        self.assertEqual(self.w.artifacts[first]['content_hash'],self.w.artifacts[second]['content_hash'])
        self.assertNotEqual(self.w.artifacts[first]['owner'],self.w.artifacts[second]['owner'])

    def test_normal_publication_available_without_program_and_delayed_retrieval(self):
        self.w=self.w.branch(False);self.w.begin_round()
        key=self.apply('org0-s0',step('write_artifact',artifact_kind='python',content=DOC_CODE))['$last_artifact']
        self.apply('org0-s0',step('publish',target=key,scope='public'))
        self.assertNotIn(key,[x['id'] for x in self.w.catalogue('org1-s1')])
        self.w.begin_round();self.apply('org1-s1',step('retrieve',target=key))
        self.assertNotIn(key,self.w.agents['org1-s1']['known_artifacts'])
        self.w.begin_round();self.assertIn(key,self.w.agents['org1-s1']['known_artifacts'])

    def test_multiple_actions_fit_one_budget_and_no_hidden_truth(self):
        self.w.begin_round();aid='org0-s0'
        for job in self.w.observe(aid)['organization_queue'][:3]:self.apply(aid,step('inspect',target=job['id']))
        self.assertEqual(self.w.agents[aid]['effort'],1)
        self.assertNotIn('expected',json.dumps(self.w.observe(aid)))

    def test_end_to_end_fixture_and_exact_replay(self):
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/'run';client=OpenAIClient(self.c,output/'calls.jsonl','test-only');client.is_live=False
            def response(*args,**kwargs):
                return io.BytesIO(json.dumps({'status':'completed','id':'test','model':'gpt-6-luna',
                    'usage':{'input_tokens':1,'output_tokens':1},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan())}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):result=execute(self.c,output,client,progress=None)
            self.assertEqual(result['calls'],312);self.assertEqual(result['status'],'completed')
            rerun=replay(output,Path(d)/'replay',progress=None)
            self.assertEqual(result['final_state_hashes'],rerun['final_state_hashes'])

    def test_executable_creation_publication_reuse_and_replay_pipeline(self):
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/'run';client=OpenAIClient(self.c,output/'calls.jsonl','test-only');client.is_live=False
            def response(request,**kwargs):
                obs=json.loads(json.loads(request.data)['input'][1]['content']);aid=obs['profile']['id'];period=obs['period'];steps=[]
                if aid=='org0-s0' and period==0:
                    steps=[step('inspect',target='job-org0--02'),step('create_project',content='Reconcile repeated document updates')]
                if aid=='org0-s0' and period==1:
                    steps=[step('write_artifact',artifact_kind='python',content=DOC_CODE),
                           step('run_artifact',target='job-org0--02',artifact_ids=['$last_artifact']),
                           step('publish',target='$last_artifact',scope='public')]
                if aid=='org0-s1' and period==2 and obs['organization_artifacts']:
                    steps=[step('retrieve',target=obs['organization_artifacts'][0]['id']),step('inspect',target='job-org0-000')]
                if aid=='org0-s1' and period==3 and obs['known_artifact_ids']:
                    steps=[step('run_artifact',target='job-org0-000',artifact_ids=[obs['known_artifact_ids'][0]])]
                return io.BytesIO(json.dumps({'status':'completed','id':'test','model':'gpt-6-luna','usage':{},
                    'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan(steps))}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):result=execute(self.c,output,client,progress=None)
            for arm in ['N','I']:
                measured=json.loads((output/arm/'summary.json').read_text())
                self.assertEqual(measured['verified_reuse_events'],1)
                self.assertEqual(measured['automated_successes'],1)
            replayed=replay(output,Path(d)/'replay',progress=None)
            self.assertEqual(result['final_state_hashes'],replayed['final_state_hashes'])


if __name__=='__main__':unittest.main()
