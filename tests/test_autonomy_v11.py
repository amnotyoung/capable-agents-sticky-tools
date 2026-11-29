from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ai_champ_mas.autonomy_v11 import Society
from ai_champ_mas.autonomy_v11_schema import PLAN
from ai_champ_mas.autonomy_v11_runner import execute, replay, validate_config
from ai_champ_mas.provider import OpenAIClient, canonical, digest
from ai_champ_mas.schema import validate
from test_autonomy_v10 import step
from test_autonomy_v07 import DOC

ROOT=Path(__file__).resolve().parents[1]


def plan(actions=(), follow=False, agenda=None):
    return {'project_state': {k:'' for k in ['problem','objective','working_hypothesis','next_checkpoint','collaboration_needs']},
        'plan':list(actions),'brief_reason':'Deterministic software fixture, not research evidence.',
        'memory_note':'','request_followup':follow,'improvement_update':agenda,
        'scheduled_contribution':{'choice':'none','content':'','artifact_ids':[]}}


class V11Tests(unittest.TestCase):
    def setUp(self):
        self.c=validate_config(json.loads((ROOT/'configs/autonomy_v11_seed101.json').read_text()))
        self.w=Society(self.c)

    def act(self,aid,op,**kw):
        local={'created':[],'used_ai':False,'$ai_content':self.w.agents[aid]['ai_content']}
        self.w.apply(aid,step(op,**kw),self.w.observe(aid),local,None,'fixture')
        return local

    def test_one_action_and_optional_agenda_schema(self):
        validate(plan([step('wait')]),PLAN)
        with self.assertRaises(ValueError):validate(plan([step('wait'),step('wait')]),PLAN)
        self.assertTrue(all(x is None for x in self.w.improvement_agendas.values()))

    def test_agenda_survives_current_task_changes_and_can_be_abandoned(self):
        self.w.begin_round();a='org0-s0'
        agenda={'status':'considering','problem':'Repeated file interpretation','desired_change':'Fewer avoidable mistakes','approach':'Consider alternatives','next_checkpoint':'Inspect evidence','evidence_ids':[]}
        self.w.apply_plan(a,plan([],agenda=agenda),self.w.observe(a),None,'fixture')
        self.w.apply_plan(a,plan(),self.w.observe(a),None,'fixture')
        self.assertEqual(self.w.observe(a)['improvement_agenda'],agenda)
        self.assertFalse(self.w.artifacts or self.w.projects)
        self.w.apply_plan(a,plan([],agenda={**agenda,'status':'abandoned'}),self.w.observe(a),None,'fixture')
        self.assertEqual(self.w.improvement_agendas[a]['status'],'abandoned')

    def test_directory_is_metadata_and_grant_is_optional_and_delayed(self):
        self.w.begin_round();mentor='mentor-0';job='job-org0-000-extra1'
        obs=self.w.observe(mentor)
        self.assertTrue(obs['public_problem_directory']);self.assertFalse(obs['inspected_payloads'])
        self.assertNotIn('files',canonical(obs['public_problem_directory']))
        self.assertNotIn('"expected":',canonical(obs))
        with self.assertRaises(ValueError):self.act(mentor,'read_case',target=job)
        self.assertEqual(self.w.agents[mentor]['effort'],4)
        self.act(mentor,'request_job_access',target=job,content='Investigate possible processing methods.')
        self.assertFalse(self.w.knows_job(mentor,self.w.jobs[job]))
        self.assertNotIn('respond_access_request',self.w.observe('org0-s0')['operations'])
        self.w.begin_round()
        self.act('org0-s0','respond_access_request',target='access-0000',content='grant',description='Synthetic case sharing allowed.')
        self.assertFalse(self.w.knows_job(mentor,self.w.jobs[job]))
        self.w.jobs[job].update(status='completed',completed_by='org0-s1',completed_period=1)
        self.w.begin_round()
        self.act(mentor,'read_case',target=job)
        o=self.w.observe(mentor)
        self.assertEqual(o['case_evidence'][0]['id'],job)
        self.assertNotIn('"expected":',canonical(o))
        self.assertNotIn('submit',o['operations']);self.assertNotIn('share_job',o['operations'])

    def test_refusal_and_ignore_never_grant_access(self):
        self.w.begin_round();job='job-org0-000-extra1'
        self.act('mentor-0','request_job_access',target=job,content='Optional request')
        self.w.begin_round();self.w.begin_round()
        self.assertFalse(self.w.knows_job('mentor-0',self.w.jobs[job]))
        self.act('org0-m','respond_access_request',target='access-0000',content='decline',description='Decline this request.')
        self.w.begin_round()
        self.assertFalse(self.w.knows_job('mentor-0',self.w.jobs[job]))
        self.assertEqual(self.w.access_requests['access-0000']['status'],'declined')

    def test_other_organization_cannot_grant(self):
        self.w.begin_round();self.act('mentor-0','request_job_access',target='job-org0-000-extra1',content='Request')
        self.w.begin_round()
        with self.assertRaises(ValueError):self.act('org1-m','respond_access_request',target='access-0000',content='grant')

    def test_contextual_test_needs_case_permission_and_does_not_submit(self):
        self.w.begin_round();aid='mentor-0';job='job-org0-000-extra1'
        key=self.act(aid,'write_artifact',artifact_kind='python',content=DOC,description='Generic register parser')['$last_artifact']
        self.act(aid,'prepare_artifact',target=key)
        with self.assertRaises(ValueError):self.act(aid,'test_artifact',target=key,content=job)
        self.w.jobs[job]['readers'].append(aid)
        self.w.begin_round();self.act(aid,'read_case',target=job)
        self.act(aid,'read_reference',target=self.w.jobs[job]['reference_id'])
        self.w.begin_round();self.act(aid,'test_artifact',target=key,content=job)
        record=self.w.artifacts[key]['tests'][-1]
        self.assertEqual(record['organization'],'org0');self.assertEqual(record['passed'],2)
        self.assertEqual(self.w.jobs[job]['status'],'open')
        with self.assertRaises(ValueError):self.act(aid,'submit',target=job,content=json.dumps({'answers':self.w.jobs[job]['expected']}))

    def test_funded_work_commits_at_zero_effort(self):
        self.w.begin_round();aid='org0-s0'
        key=self.act(aid,'invest_work',draft_operation='write_artifact',artifact_kind='note',content='A saved note',description='Fixture',effort_units='2')['$last_work']
        self.w.agents[aid]['effort']=0
        self.act(aid,'finish_work',target=key)
        self.assertEqual(self.w.agents[aid]['effort'],0)
        self.assertEqual(self.w.work_records[key]['status'],'consumed')

    def test_collision_can_replan_without_more_effort(self):
        w=self.w;actors={'org0-s0','org0-s1'};seen=[]
        class Fixture:
            def complete(self,system,o,schema,meta):
                aid=o['profile']['id'];phase=meta['phase'];seen.append((aid,phase,o))
                if aid not in actors:return plan([step('wait')])
                target='job-org0-000' if phase<2 else 'job-org0-000-extra1'
                if phase in [0,2]:return plan([step('inspect',target=target)],True)
                if phase == 3:return plan([step('invest_work',draft_operation='submit',target=target,content=json.dumps({'answers':w.jobs[target]['expected']}),effort_units='2')],True)
                return plan([step('submit',target=target,content=json.dumps({'answers':w.jobs[target]['expected']}))],True)
        w.step(Fixture(),'fixture')
        successes=[e for e in w.events if e['kind']=='service_result' and e['correct']]
        self.assertEqual(len(successes),1)
        self.assertTrue(any(x['invested']==2 and x['required']==3 for x in w.work_records.values()))
        self.assertTrue(any(phase==3 for aid,phase,o in seen))
        self.assertTrue(all(a['effort']>=0 for a in w.agents.values()))
        self.assertTrue(all(n<=4 for n in w.decision_counts.values()))

    def test_AI_draft_observed_on_next_decision_and_bound_to_job(self):
        w=self.w;aid='org0-s0';job='job-org0-000-extra1';seen=[]
        class Fixture:
            def complete(self,system,o,schema,meta):
                if meta['kind']=='ai_service':return {'content':json.dumps({'answers':w.jobs[job]['expected']})}
                if meta['actor']!=aid:return plan([step('wait')])
                seen.append(o)
                return [plan([step('inspect',target=job)],True),plan([step('ask_ai',target=job,content='Check this case')],True),plan([step('submit_ai',target=job)],False)][meta['phase']]
        w.step(Fixture(),'fixture')
        self.assertIn(job,seen[2]['ai_drafts_by_job'])
        self.assertEqual(w.jobs[job]['status'],'completed')
        self.assertEqual(w.agents[aid]['effort'],1)
        self.assertIsNone(w.observe(aid)['ai_response'])

    def test_wait_yields_and_does_not_force_four_calls(self):
        class Fixture:
            def complete(self,*args):return plan([step('wait')],True)
        self.w.step(Fixture(),'fixture')
        self.assertTrue(all(n==1 for n in self.w.decision_counts.values()))
        self.assertTrue(all(a['effort']==4 for a in self.w.agents.values()))

    def test_general_AI_coding_advice_is_visible_without_job_binding(self):
        w=self.w;aid='org0-s0';seen=[]
        class Fixture:
            def complete(self,system,o,schema,meta):
                if meta['kind']=='ai_service':return {'content':DOC}
                if meta['actor']!=aid:return plan([step('wait')])
                seen.append(o)
                return plan([step('ask_ai',content='Help me consider a generic parser')],True) if meta['phase']==0 else plan([step('wait')])
        w.step(Fixture(),'fixture')
        self.assertEqual(seen[1]['general_ai_advice']['content'],DOC)
        self.assertEqual(seen[1]['ai_drafts_by_job'],{})
        self.assertIsNone(seen[1]['ai_response'])

    def test_pair_workloads_and_forecasts_match_and_duties_are_visible(self):
        n,i=self.w.branch(False),self.w.branch(True)
        n.begin_round();i.begin_round();aid=i.nominees[0]
        a,b=n.observe(aid),i.observe(aid)
        self.assertEqual(a['planning_context']['demand_forecast'],b['planning_context']['demand_forecast'])
        self.assertFalse(a['planning_context']['your_known_upcoming_duties'])
        self.assertTrue(b['planning_context']['your_known_upcoming_duties'])
        self.assertEqual({k:j['payload'] for k,j in n.jobs.items()},{k:j['payload'] for k,j in i.jobs.items()})

    def test_full_fixture_pair_replays(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'run';client=OpenAIClient(self.c,out/'calls.jsonl','offline-fixture');client.is_live=False
            def response(*args,**kw):
                return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna','usage':{},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan([step('wait')]))}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):result=execute(self.c,out,client,progress=None)
            restored=replay(out,Path(tmp)/'replay',progress=None)
            self.assertEqual(result['calls'],700)
            self.assertEqual(result['final_state_hashes'],restored['final_state_hashes'])


if __name__=='__main__':unittest.main()
