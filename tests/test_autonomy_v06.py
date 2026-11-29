from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_champ_mas.autonomy_v06 import Society, InvalidAction
from ai_champ_mas.autonomy_v06_analysis import summarize
from ai_champ_mas.autonomy_v06_runner import execute, replay
from ai_champ_mas.provider import OpenAIClient
from ai_champ_mas.runner import ROOT, load_config
from test_autonomy import DOC_CODE, step as old_step, plan as old_plan


def step(op='wait', **kwargs):
    return {**old_step(op), 'description': '', 'knowledge_sources': [], **kwargs}


def plan(actions=(), contribution=None):
    return {**old_plan(actions), 'scheduled_contribution': contribution or
            {'choice': 'none', 'content': '', 'artifact_ids': []}}


class V06Tests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / 'configs/autonomy_v06.json')
        self.world = Society(self.config)

    def apply(self, aid, action):
        local = {'created': [], 'used_ai': False, '$ai_content': None}
        self.world.apply(aid, action, self.world.observe(aid), local, None, 'test')
        return local

    def test_closed_and_uninspected_work_reject_without_spending_or_mutation(self):
        self.world.begin_round()
        job = self.world.jobs['job-org0-000']
        before = self.world.snapshot()
        with self.assertRaisesRegex(InvalidAction, 'inspect the job'):
            self.apply('org0-s0', step('submit', target=job['id'], content='{}'))
        self.assertEqual(self.world.snapshot(), before)
        self.world.jobs[job['id']]['status'] = 'completed'
        before = self.world.snapshot()
        with self.assertRaisesRegex(InvalidAction, 'already completed'):
            self.apply('org0-s0', step('submit', target=job['id'], content='{}'))
        self.assertEqual(self.world.snapshot(), before)

    def test_payload_status_and_completed_archive_are_consistent(self):
        self.world.begin_round()
        self.apply('org0-s0', step('inspect', target='job-org0-000'))
        self.assertEqual(self.world.observe('org0-s0')['inspected_payloads'][0]['status'], 'open')
        self.world.jobs['job-org0-000']['status'] = 'completed'
        obs = self.world.observe('org0-s0')
        self.assertEqual(obs['inspected_payloads'], [])
        self.assertEqual(obs['recently_completed_jobs'][0]['id'], 'job-org0-000')
        self.assertNotIn('expected', json.dumps(obs))

    def test_claims_contend_expire_and_do_not_assign_colleagues(self):
        self.world.begin_round()
        self.apply('org0-s0', step('claim_job', target='job-org0-000'))
        before = self.world.snapshot()
        with self.assertRaisesRegex(InvalidAction, 'reserved by another'):
            self.apply('org0-s1', step('claim_job', target='job-org0-000'))
        self.assertEqual(self.world.snapshot(), before)
        self.world.begin_round()
        obs = self.world.observe('org0-s1')
        self.assertEqual(next(j['claim'] for j in obs['organization_queue'] if j['id']=='job-org0-000'), 'org0-s0')
        self.world.begin_round()
        self.apply('org0-s1', step('claim_job', target='job-org0-000'))
        self.assertEqual(self.world.jobs['job-org0-000']['status'], 'open')

    def test_scheduled_delivery_spends_time_but_creates_no_tool_or_project(self):
        n, self.world = self.world.branch(False), self.world.branch(True)
        n.begin_round(); self.world.begin_round()
        aid = self.world.nominees[0]
        self.assertEqual(self.world.agents[aid]['sessions'], [0])
        self.assertEqual(self.world.agents[aid]['effort'], 2)
        self.assertEqual(n.agents[aid]['effort'], 4)
        self.assertEqual(self.world.jobs, n.jobs)
        self.assertEqual(self.world.projects, {})
        self.assertEqual(self.world.artifacts, {})
        self.assertTrue(self.world.observe(aid)['knowledge_sources'])
        self.assertNotIn('attend_training', self.world.observe(aid)['operations'])

    def test_descriptions_reach_normal_public_catalogue_without_quality_bonus(self):
        self.world.begin_round()
        key = self.apply('org0-s0', step('write_artifact', artifact_kind='python',
            content='def solve(p): return {}', description='Unvalidated example; accepts any payload'))['$last_artifact']
        self.apply('org0-s0', step('publish', target=key, scope='public'))
        self.world.begin_round()
        meta = self.world.metadata(next(a for a in self.world.catalogue('org1-s1') if a['id']==key))
        self.assertEqual(meta['author_description'], 'Unvalidated example; accepts any payload')
        self.assertTrue(meta['description_is_unverified'])
        self.assertEqual(meta['tests'], [])

    def test_actual_wrong_answer_spends_effort_but_invalid_json_rolls_back(self):
        self.world.begin_round()
        self.apply('org0-s0', step('inspect', target='job-org0-000'))
        before = self.world.snapshot()
        with self.assertRaisesRegex(InvalidAction, 'concrete JSON'):
            self.apply('org0-s0', step('submit', target='job-org0-000', content='not json'))
        self.assertEqual(self.world.snapshot(), before)
        self.apply('org0-s0', step('submit', target='job-org0-000', content='{"answers":{}}'))
        self.assertEqual(self.world.agents['org0-s0']['effort'], 0)
        self.assertEqual(self.world.jobs['job-org0-000']['status'], 'open')

    def test_attribution_is_reported_without_altering_success_or_learning(self):
        self.world = self.world.branch(True); self.world.begin_round()
        aid = self.world.nominees[0]
        source = self.world.agents[aid]['knowledge_sources'][0]['source_id']
        self.apply(aid, step('wait', knowledge_sources=[source, 'made-up-source']))
        event = self.world.events[-1]
        self.assertEqual(event['accessible_sources'], [source])
        self.assertEqual(event['unsupported_sources'], ['made-up-source'])
        self.assertEqual(event['successful_service_events'], [])
        self.assertEqual(summarize(self.world)['self_report_source_linked_successes'], 0)

    def test_clinic_supplies_encounter_but_no_team_or_artifact(self):
        self.world = self.world.branch(True)
        for _ in range(self.config['hackathon_round'] + 1):
            self.world.begin_round(); self.world.end_round()
        self.assertEqual(len(self.world.hackathon), 3)
        self.assertEqual(self.world.artifacts, {})
        self.assertEqual(self.world.projects, {})
        self.world.begin_round()
        self.assertTrue(any(e['kind']=='contact_received' and e['context']=='hackathon' for e in self.world.events))

    def test_complete_pair_lecture_delivery_and_exact_replay_without_adoption(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)/'run'
            client = OpenAIClient(self.config, output/'calls.jsonl', 'test-only'); client.is_live = False
            def response(request, **kwargs):
                obs = json.loads(json.loads(request.data)['input'][1]['content'])
                contribution = ({'choice': 'provide', 'content': 'Fixture lecture: check assumptions before use.', 'artifact_ids': []}
                                if obs['scheduled_lecture'] else None)
                return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna',
                    'usage':{},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan(contribution=contribution))}]}]}).encode())
            with patch.object(client.opener, 'open', side_effect=response):
                result = execute(self.config, output, client, progress=None)
            self.assertEqual(result['calls'], 312)
            summary = json.loads((output/'I/summary.json').read_text())
            self.assertEqual(summary['instruction_exposures'], 12)
            self.assertEqual(summary['guest_lectures'], 4)
            self.assertEqual(summary['message_types']['guest_lecture'], 12)
            self.assertEqual(summary['artifacts_created'], 0)
            self.assertEqual(summary['verified_reuse_events'], 0)
            self.assertEqual(summary['knowledge_attributed_actions'], 0)
            rerun = replay(output, Path(folder)/'replay', progress=None)
            self.assertEqual(result['final_state_hashes'], rerun['final_state_hashes'])

    def test_executable_tool_and_source_link_survive_real_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)/'run'
            client = OpenAIClient(self.config, output/'calls.jsonl', 'test-only'); client.is_live = False
            def response(request, **kwargs):
                obs = json.loads(json.loads(request.data)['input'][1]['content'])
                actions = []
                if obs['profile']['id']=='org0-s0' and obs['period']==0:
                    actions=[step('inspect',target='job-org0-000'),step('write_artifact',artifact_kind='python',
                        content=DOC_CODE,description='Approved register reconciliation; JSONL inputs only'),
                        step('run_artifact',target='job-org0-000',artifact_ids=['$last_artifact'])]
                return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna','usage':{},
                    'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(plan(actions))}]}]}).encode())
            with patch.object(client.opener,'open',side_effect=response):
                result=execute(self.config,output,client,progress=None)
            prefix=json.loads((output/'branch_point.json').read_text())
            self.assertEqual(prefix['jobs']['job-org0-000']['status'],'completed')
            rerun=replay(output,Path(folder)/'replay',progress=None)
            self.assertEqual(result['final_state_hashes'],rerun['final_state_hashes'])


if __name__ == '__main__':
    unittest.main()
