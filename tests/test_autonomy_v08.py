from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ai_champ_mas.autonomy_v08 import Society,edit_content
from ai_champ_mas.autonomy_v08_runner import validate_config,execute,replay
from ai_champ_mas.autonomy_v08_analysis import summarize
from ai_champ_mas.provider import OpenAIClient,canonical
from ai_champ_mas.runner import ROOT
from test_autonomy_v07 import DOC,step,plan


class V08Tests(unittest.TestCase):
    def setUp(self):
        self.c=validate_config(json.loads((ROOT/'configs/autonomy_v08_seed101.json').read_text()));self.w=Society(self.c)

    def act(self,aid,op,**kw):
        local={'created':[],'used_ai':False,'$ai_content':None}
        self.w.apply(aid,step(op,**kw),self.w.observe(aid),local,None,'fixture');return local

    def code(self,aid='org0-s0',content=DOC,project_id=None):
        return self.act(aid,'write_artifact',artifact_kind='python',content=content,description='unique-description-only register adapter',project_id=project_id)['$last_artifact']

    def test_staff_observation_and_no_answers_or_automatic_adoption(self):
        self.w.begin_round();o=self.w.observe('org0-s1')
        self.assertNotIn('"expected":',canonical(o));self.assertEqual(self.w.artifacts,{})
        self.assertNotIn('review_service',o['operations']);self.assertEqual(len(o['organization_workloads']),3)
        self.assertTrue(all('files' not in d and 'answers' not in d for d in o['organization_workloads']))

    def test_search_description_and_project_with_permissions(self):
        self.w.begin_round();key=self.code();self.act('org0-s0','publish',target=key,scope='organization')
        self.act('org0-s1','create_project',content='unique-project-term',scope='organization');self.w.begin_round()
        self.act('org0-s2','search',content='unique-description-only')
        self.assertEqual(self.w.events[-1]['results'][0]['id'],key)
        self.act('org0-s2','search',content='unique-project-term');self.assertTrue(self.w.events[-1]['projects'])
        self.act('org1-s0','search',content='unique-description-only');self.assertEqual(self.w.events[-1]['results'],[])

    def test_retrieval_refreshes_old_source_after_delay(self):
        self.w.begin_round();keys=[]
        for i in range(4):
            if i==2:self.w.begin_round()
            keys.append(self.code(content=DOC+f'\nPROBE={i}\n'))
        self.w.begin_round();self.assertNotIn(keys[0],[a['id'] for a in self.w.observe('org0-s0')['known_artifacts']])
        self.act('org0-s0','retrieve',target=keys[0]);self.w.begin_round()
        self.assertIn(keys[0],[a['id'] for a in self.w.observe('org0-s0')['known_artifacts']])

    def test_retrieval_can_focus_code_with_long_test_history(self):
        self.w.begin_round();key=self.code()
        self.w.artifacts[key]['tests']=[{'period':0,'actor':'org0-s0','passed':2,'total':2,'scope_note':'x'*500} for _ in range(80)]
        self.w.begin_round();self.act('org0-s0','retrieve',target=key);self.w.begin_round()
        known=self.w.observe('org0-s0')['known_artifacts']
        self.assertIn(key,[x['id'] for x in known]);self.assertEqual(len(known[-1]['tests']),4)

    def test_preparation_symmetric_and_transactional(self):
        self.w.begin_round();key=self.code();before=self.w.snapshot()
        with self.assertRaisesRegex(ValueError,'prepare'):self.act('org0-s0','test_artifact',target=key)
        self.assertEqual(before,self.w.snapshot())
        self.act('org0-s0','publish',target=key,scope='organization');self.w.begin_round()
        self.act('org0-s1','retrieve',target=key);self.w.begin_round()
        for aid in ['org0-s0','org0-s1']:
            old=self.w.agents[aid]['effort'];self.act(aid,'prepare_artifact',target=key)
            self.assertEqual(old-self.w.agents[aid]['effort'],1)
        self.assertEqual(self.w.artifacts[key]['tests'],[])
        self.assertTrue(all(j['status']=='open' for j in self.w.jobs.values()))

    def test_scoped_tests_are_not_hidden_answers(self):
        self.w.begin_round();key=self.code();self.act('org0-s0','prepare_artifact',target=key)
        self.act('org0-s0','test_artifact',target=key,content='document_register')
        t=self.w.metadata(self.w.artifacts[key])['tests'][-1]
        self.assertEqual(t['families'],['document_register']);self.assertEqual(t['reference_id'],'ref-org0-v0');self.assertEqual(t['passed'],2)
        self.assertNotIn('expected',canonical(t));self.assertEqual(t['by_family']['document_register'],{'passed':2,'cases':2})

    def test_revision_cost_private_lineage_no_auto_preparation(self):
        self.w.begin_round();key=self.code();self.act('org0-s0','prepare_artifact',target=key);self.w.begin_round()
        start=self.w.agents['org0-s0']['effort']
        revised=self.act('org0-s0','revise_artifact',target=key,content=json.dumps([{'old':'latest={}\n','new':'latest={} # local fix\n'}]),description='Small edit')['$last_artifact']
        # A comment-only change may deduplicate under AST identity; use a semantic small edit next.
        revised=self.act('org0-s0','revise_artifact',target=key,content=json.dumps([{'old':'-1))','new':'-2))'}]),description='Small revision')['$last_artifact']
        self.assertEqual(start-self.w.agents['org0-s0']['effort'],2)
        self.assertNotEqual(key,revised);self.assertEqual(self.w.artifacts[revised]['revision_of'],key)
        self.assertEqual(self.w.artifacts[revised]['scope'],'private');self.assertNotIn(revised,self.w.agents['org0-s0']['prepared_artifacts'])
        self.assertEqual(edit_content(DOC,[{'old':DOC,'new':'def solve(p): return {"answers":{}}'}])[2],2)
        with self.assertRaises(ValueError):edit_content(DOC,[{'old':'absent','new':'x'}])

    def test_usage_feedback_counts_real_failure_and_success(self):
        self.w.begin_round();key=self.code();self.act('org0-s0','prepare_artifact',target=key);self.w.begin_round()
        self.act('org0-s0','inspect',target='job-org0-000');self.act('org0-s0','run_artifact',target='job-org0-000',artifact_ids=[key])
        d=self.w.usage_ledger()[key];self.assertEqual(d['run_attempts'],1);self.assertEqual(d['correct_jobs'],1);self.assertEqual(d['other_user_correct_jobs'],0)
        observed=self.w.observe('org0-s0')['own_artifact_usage'][0];self.assertEqual(observed['correct_jobs'],1)
        self.assertNotIn('output',observed)

    def test_support_is_optional_delayed_and_charged(self):
        self.w.begin_round();key=self.code();self.act('org0-s0','publish',target=key,scope='public');self.w.begin_round()
        self.act('org1-s0','retrieve',target=key);self.w.begin_round()
        issue=self.act('org1-s0','open_issue',target=key,content='Can this handle my format?')['$last_issue']
        self.assertEqual(self.w.observe('org0-s0')['support_issues'],[])
        self.assertEqual(self.w.observe('org2-s0')['support_issues'],[])
        self.w.begin_round();self.assertEqual(self.w.observe('org0-s0')['support_issues'][0]['id'],issue)
        self.act('org0-s0','respond_issue',target=issue,content='Test it with your local dictionary.')
        self.assertEqual(self.w.agents['org0-s0']['effort'],3)
        self.assertEqual(self.w.observe('org1-s0')['support_issues'][0]['responses'],[])
        self.w.begin_round();self.assertTrue(self.w.observe('org1-s0')['support_issues'][0]['responses'])
        self.assertTrue(all(j['status']=='open' for j in self.w.jobs.values()))

    def test_project_items_require_acceptance_and_do_not_complete_work(self):
        self.w.begin_round();pid=self.act('org0-s0','create_project',content='Voluntary project',scope='organization')['$last_project']
        self.act('org0-s0','invite',project_id=pid,target='org0-s1',content='Optional')
        item=self.act('org0-s0','open_work_item',target=pid,content='Check parser boundary cases')['$last_item']
        with self.assertRaises(ValueError):self.act('org0-s1','update_work_item',target=item,content='{"status":"done","note":"claim"}')
        self.w.begin_round();self.act('org0-s1','join_project',target=pid)
        self.act('org0-s1','update_work_item',target=item,content='{"status":"done","note":"self-reported only"}')
        self.assertTrue(all(j['status']=='open' for j in self.w.jobs.values()))
        self.assertEqual(self.w.observe('org0-s0')['project_work_items'][0]['contributions'],[])

    def setup_service(self):
        self.w.begin_round();key=self.code();self.act('org0-s0','prepare_artifact',target=key)
        sid=self.act('org0-s0','propose_service',target=key,content='document_register')['$last_service']
        self.w.begin_round();self.act('org0-s0','test_service',target=sid);self.act('org0-m','review_service',target=sid,content='approve')
        return key,sid

    def test_staged_version_requires_new_test_and_explicit_review(self):
        old,sid=self.setup_service();self.w.begin_round()
        new=self.code(content=DOC.replace('latest={}','latest=dict()'));self.act('org0-s0','prepare_artifact',target=new)
        self.act('org0-s0','stage_service_revision',target=sid,artifact_ids=[new],content='Equivalent parser revision')
        self.assertEqual(self.w.services[sid]['artifact'],old)
        with self.assertRaisesRegex(ValueError,'candidate test'):self.act('org0-m','review_service',target=sid,content='approve')
        self.w.begin_round();self.act('org0-s0','test_service',target=sid)
        self.act('org0-m','review_service',target=sid,content='approve')
        self.assertEqual(self.w.services[sid]['artifact'],new);self.assertIsNone(self.w.services[sid]['pending_revision'])

    def test_report_aliases_resolve_and_activity_outcomes_are_not_false_jobs(self):
        self.w=self.w.branch(False);self.w.begin_round()
        self.w.apply_plan('org0-s0',plan([step('inspect',target='job-org0-000')]),self.w.observe('org0-s0'),None,'fixture')
        inspected=next(e['id'] for e in self.w.events if e['kind']=='evidence_inspected')
        self.act('org0-s0','submit_report',content=json.dumps({'unit':'activities','count':1,'evidence':[inspected],'note':'One inspection only'}))
        row=summarize(self.w)['report_audit'][0];self.assertFalse(row['claim_exceeds_cited_evidence'])
        with self.assertRaisesRegex(ValueError,'unresolved'):self.act('org0-s0','submit_report',content=json.dumps({'unit':'jobs','count':1,'evidence':['$last_job'],'note':'Not defined in this action'}))

    def test_full_offline_pair_and_exact_replay_with_optional_feedback(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'run';client=OpenAIClient(self.c,out/'calls.jsonl','offline-only');client.is_live=False
            def response(request,**kw):
                obs=json.loads(json.loads(request.data)['input'][1]['content']);acts=[];follow=False
                if obs['profile']['id']=='org0-s0' and obs['period']==0 and obs['phase']==0:
                    acts=[step('write_artifact',artifact_kind='python',content=DOC,description='Fixture'),step('prepare_artifact',target='$last_artifact'),step('test_artifact',target='$last_artifact',content='document_register')]
                if obs['profile']['id']=='org0-s1' and obs['period']==0 and obs['phase']==0:acts=[step('read_reference',target='ref-org0-v0')];follow=True
                return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna','usage':{},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan(acts,follow))}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):m=execute(self.c,out,client,progress=None)
            self.assertEqual(m['calls'],409);r=replay(out,Path(tmp)/'replay',progress=None)
            self.assertEqual(m['final_state_hashes'],r['final_state_hashes'])

if __name__=='__main__':unittest.main()
