from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
import sys
from unittest.mock import patch
from ai_champ_mas.autonomy_v12 import Society, failure_events
from ai_champ_mas.autonomy_v11 import Society as Legacy
from ai_champ_mas.autonomy_v12_schema import plan_schema, REMOVED
from ai_champ_mas.autonomy_v12_readiness import readiness
from ai_champ_mas.autonomy_v12_analysis import summarize
from ai_champ_mas.autonomy_v12_runner import validate_config, execute, replay
from ai_champ_mas.autonomy_v12_budget import Budget
from ai_champ_mas.provider import OpenAIClient, ProviderError, canonical
from ai_champ_mas.schema import validate
from test_autonomy_v11 import plan
from test_autonomy_v10 import step
ROOT=Path(__file__).resolve().parents[1]

def config(v='E',seed=4101):
    return validate_config(json.loads((ROOT/f'configs/autonomy_v12_{v}_seed{seed}.json').read_text()))

class Wait:
    is_live=False
    def complete(self,*args):return plan([step('wait')],True)

class MinimalTests(unittest.TestCase):
    def test_all_40_fixed_configs_and_schema(self):
        for seed in range(4101,4109):
            for v in 'ABCDE':
                c=config(v,seed);self.assertEqual(c['post_rounds'],48)
        ops=plan_schema(True)['properties']['plan']['items']['properties']['operation']['enum']
        self.assertEqual(len(ops),34);self.assertFalse(set(ops)&REMOVED)
        self.assertEqual(len(plan_schema(False)['properties']['plan']['items']['properties']['operation']['enum']),53)
        with self.assertRaises(ValueError):validate(plan([step('create_project')]),plan_schema(True))
        with self.assertRaises(ValueError):validate(plan([step('message',project_id='p')]),plan_schema(True))

    def test_A_observations_and_events_equal_v11(self):
        c=config('A');a,b=Society(c),Legacy(c)
        self.assertEqual(a.prompt(),__import__('ai_champ_mas.autonomy_v11',fromlist=['PROMPT']).PROMPT)
        for _ in range(3):
            a.step(Wait(),'fixture');b.step(Wait(),'fixture')
            self.assertEqual(a.events,b.events)
            for aid in a.agents:self.assertEqual(a.observe(aid),b.observe(aid))

    def test_initial_states_and_workload_matching_all_variants(self):
        worlds=[Society(config(v)) for v in 'ABCDE']
        for w in worlds[1:]:
            self.assertEqual(worlds[0].agents,w.agents)
            self.assertEqual(worlds[0].jobs,w.jobs)
            self.assertEqual(worlds[0].nominees,w.nominees)
        n,i=worlds[-1].branch(False),worlds[-1].branch(True)
        for _ in range(10):
            n.step(Wait(),'N');i.step(Wait(),'I')
            self.assertEqual(n.jobs,i.jobs)
        self.assertEqual(sum(e['units'] for e in i.events if e['kind']=='effort_spent' and e['operation'].startswith('scheduled_')),38)
        self.assertEqual(sum(e['units'] for e in n.events if e['kind']=='effort_spent'),0)
        self.assertFalse(i.projects or i.services or i.issues or i.work_items)
        self.assertEqual(summarize(i)['projects_created'],None)

    def test_readiness_is_pure_and_preserves_every_underlying_field(self):
        b=Society(config('B'));b.begin_round()
        d=Society(config('D'));d.__dict__=deepcopy(b.__dict__);d.config['variant']='D'
        for aid in b.agents:
            old=b.observe(aid);new=d.observe(aid);card=new.pop('readiness')
            self.assertEqual(old,new);self.assertEqual(card,readiness(old))
            self.assertEqual(card['decision_slots_remaining_including_this'],4)
        frozen=d.observe('org0-s0');d.jobs[next(iter(d.jobs))]['status']='completed'
        self.assertEqual(frozen['readiness'],readiness({k:v for k,v in frozen.items() if k!='readiness'}))

    def test_rejection_followup_does_not_force_cooperation_or_add_effort(self):
        for v,expected in [('B',1),('C',2),('D',1),('E',2)]:
            w=Society(config(v));aid='org0-s0';seen=[]
            class Fixture:
                def complete(self,system,o,schema,meta):
                    if meta['actor']!=aid:return plan([step('wait')])
                    seen.append(o)
                    return plan([step('inspect',target='absent')]) if meta['phase']==0 else plan([step('wait')])
            w.step(Fixture(),'fixture')
            self.assertEqual(w.decision_counts[aid],expected);self.assertEqual(w.agents[aid]['effort'],4)
            self.assertFalse(w.artifacts or w.projects)
            if expected==2:self.assertTrue(any(e['kind']=='action_result' and not e['accepted'] for e in seen[1]['recent_outcomes']))

    def test_empty_plan_wait_and_success_do_not_force_feedback(self):
        for action,follow in [([],True),([step('wait')],True),([step('inspect',target='job-org0-000')],False)]:
            w=Society(config());aid='org0-s0'
            class Fixture:
                def complete(self,system,o,schema,meta):return plan(action,follow) if meta['actor']==aid else plan([step('wait')])
            w.step(Fixture(),'fixture');self.assertEqual(w.decision_counts[aid],1)

    def test_failures_are_symmetric_and_slots_bounded(self):
        w=Society(config())
        class Fixture:
            def complete(self,system,o,schema,meta):return plan([step('inspect',target='absent')])
        w.step(Fixture(),'fixture')
        self.assertTrue(all(n==4 for n in w.decision_counts.values()))
        self.assertTrue(all(a['effort']==4 for a in w.agents.values()))
        examples=[{'kind':'service_result','correct':False}, {'kind':'code_execution','result':{'ok':False}},
                  {'kind':'workflow_execution','error':None,'correct':False},
                  {'kind':'artifact_tested','results':[{'passed':False}]},
                  {'kind':'workflow_tested','result':{'passed':0,'total':1}}]
        for e in examples:self.assertEqual(failure_events([{'id':'e',**e}]),['e'])

    def test_no_feedback_without_resources_except_existing_funded_commit(self):
        w=Society(config());aid='org0-s0'
        class Fixture:
            def complete(self,system,o,schema,meta):
                if meta['actor']!=aid:return plan([step('wait')])
                return plan([step('inspect',target='job-org0-000')],True) if meta['phase']==0 else plan([step('submit',target='job-org0-000',content='{}')])
        w.step(Fixture(),'fixture');self.assertEqual(w.decision_counts[aid],2);self.assertEqual(w.agents[aid]['effort'],0)
        self.assertTrue(any(e['kind']=='service_result' and not e['correct'] for e in w.events))

    def test_receipt_log_first_version_only_and_no_receipts_is_NA(self):
        w=Society(config());w.post_start=0;w.step(Wait(),'N')
        self.assertIsNone(summarize(w)['receipt_cohort']['any_use_fraction'])
        aid='mentor-0';o=w.observe(aid)
        w.apply_plan(aid,plan([step('write_artifact',artifact_kind='python',content='def solve(payload):\n return {}',description='Fixture')]),o,None,'fixture')
        key=list(w.artifacts)[0]
        for _ in range(2):w._deliver({'type':'artifact','recipient':'org0-s0','artifact':key})
        self.assertEqual(len(w.acquisition_log),1)
        self.assertTrue(summarize(w)['receipt_cohort']['rows'][0]['right_censored'])

    def test_horizon_does_not_enter_observation_or_workload(self):
        a=Society(config());b=Society({**config(),'post_rounds':24})
        for _ in range(26):
            a.step(Wait(),'fixture');b.step(Wait(),'fixture')
            self.assertEqual(a.events,b.events)
            self.assertEqual(a.observe('org1-s2'),b.observe('org1-s2'))

    def test_full_48period_fixture_exact_replay_and_checkpoint(self):
        c=config()
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'run';client=OpenAIClient(c,out/'calls.jsonl','offline-fixture');client.is_live=False
            def response(*args,**kw):
                return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna','usage':{},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan([step('wait')]))}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):result=execute(c,out,client,progress=None)
            restored=replay(out,Path(tmp)/'replay',progress=None)
            self.assertEqual(result['calls'],1372);self.assertEqual(result['final_state_hashes'],restored['final_state_hashes'])
            sys.path.insert(0,str(ROOT/'scripts'))
            from audit_v12_matrix import audit_pair
            from run_v12_matrix import compact
            freeze={'configurations':[c],'source_hashes':result['provenance']['source_hashes'],'frozen_at_utc':'2000-01-01T00:00:00+00:00'}
            before=audit_pair(out,Path(tmp)/'replay',freeze,require_live=False)
            compact(out)
            after=audit_pair(out,Path(tmp)/'replay',freeze,require_live=False)
            self.assertEqual(before,after)
            for arm in ['N','I']:
                for h in [24,48]:self.assertEqual(json.loads((out/arm/f'summary-{h}.json').read_text())['post_periods'],h)

class BudgetTests(unittest.TestCase):
    def test_durable_caps_and_unknown_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'b.sqlite';b=Budget(p,cap=.1,attempt_cap=2)
            b.reserve('1',['hello'],4096)
            self.assertEqual(Budget(p,.1,2).status()['attempts'],1)
            b.settle('1',[{'record_type':'result','usage':{'input_tokens':100,'output_tokens':20}}])
            self.assertAlmostEqual(b.status()['conservative_usd'],.0000225)
            b.reserve('2',['hello'],4096)
            with self.assertRaises(ProviderError):b.reserve('3',['hello'],4096)
            self.assertEqual(b.status()['unknown_or_inflight_attempts'],1)
            with self.assertRaises(ProviderError):Budget(p,cap=2,attempt_cap=2)
    def test_cost_cap_stops_before_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=Budget(Path(tmp)/'b',cap=.00001)
            with self.assertRaises(ProviderError):b.reserve('x',['hello'],4096)
            self.assertEqual(b.status()['attempts'],0)

if __name__=='__main__':unittest.main()
