from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_champ_mas.autonomy_v09 import Society
from ai_champ_mas.autonomy_v09_data import score
from ai_champ_mas.autonomy_v09_schema import PLAN
from ai_champ_mas.autonomy_v09_runner import validate_config, execute, replay, preflight
from ai_champ_mas.autonomy_v09_analysis import summarize
from ai_champ_mas.provider import OpenAIClient, canonical, digest
from ai_champ_mas.schema import validate
from ai_champ_mas.runner import ROOT
from test_autonomy_v07 import DOC


def step(op, **kw):
    return {'operation': op, 'target': None, 'project_id': None, 'artifact_ids': [],
            'content': '', 'artifact_kind': None, 'scope': None, 'description': '',
            'knowledge_sources': [], 'work_id': None, 'draft_operation': None, 'effort_units': '0', **kw}


def plan(actions=(), follow=False):
    return {'project_state': {k: '' for k in ['problem', 'objective', 'working_hypothesis', 'next_checkpoint', 'collaboration_needs']},
            'plan': list(actions), 'scheduled_contribution': {'choice': 'none', 'content': '', 'artifact_ids': []},
            'brief_reason': 'deterministic software fixture, not agent evidence', 'memory_note': '',
            'request_followup': follow}


class ToolFixture:
    def __init__(self, value):
        self.value, self.requests = value, []
    def complete(self, *request):
        self.requests.append(request)
        return {'content': json.dumps(self.value)}


class V09Tests(unittest.TestCase):
    def setUp(self):
        self.c = validate_config(json.loads((ROOT/'configs/autonomy_v09_seed101.json').read_text()))
        self.w = Society(self.c)

    def act(self, aid, op, client=None, obs=None, **kw):
        local = {'created': [], 'used_ai': False, '$ai_content': self.w.agents[aid]['ai_content']}
        self.w.apply(aid, step(op, **kw), obs or self.w.observe(aid), local, client, 'fixture')
        return local

    def test_initial_marginals_external_roles_and_pair_identity(self):
        for seed in [101, 202, 303]:
            w = Society({**self.c, 'seed': seed})
            self.assertEqual(len(w.agents), 14)
            people = [w.agents[a] for a in w.focal_agents]
            self.assertEqual(sum(a['experience']['genai_work_exposure'] for a in people), 8)
            self.assertEqual(sum(a['experience']['ai_training_history'] for a in people), 5)
            self.assertEqual(sum(a['experience']['genai_work_exposure'] and a['experience']['ai_training_history'] for a in people), 3)
            self.assertEqual(sum(a['experience']['coding_practice_history'] for a in people), 1)
            self.assertTrue(all(a['prior_certification_year'] is None for a in people))
            self.assertEqual(w.artifacts, {})
            n, i = w.branch(False).snapshot(), w.branch(True).snapshot()
            i['components'] = n['components']
            self.assertEqual(n, i)

    def test_overlap_extremes_preserve_marginals(self):
        for overlap in [1, 5]:
            w = Society({**self.c, 'exposure_training_overlap': overlap})
            self.assertEqual(sum(w.agents[a]['experience']['ai_training_history'] for a in w.focal_agents), 5)
            self.assertEqual(sum(all(w.agents[a]['experience'][x] for x in ['ai_training_history', 'genai_work_exposure']) for a in w.focal_agents), overlap)

    def test_observations_no_answers_and_common_action_schema(self):
        self.w.begin_round()
        validate(plan([step('wait')]), PLAN)
        for aid in self.w.agents:
            obs = self.w.observe(aid)
            self.assertNotIn('"expected":', canonical(obs))
            self.assertLessEqual(len(canonical(obs)), self.c['max_observation_chars'])
            self.assertIn('write_artifact', obs['operations'])
            if aid in self.w.alumni:
                self.assertNotIn('submit', obs['operations'])
                self.assertFalse(obs['inspected_payloads'])
        self.assertEqual(preflight(self.c)['maximum_successful_calls'], 2100)

    def test_duty_accounting_is_30_focal_8_external(self):
        self.w = self.w.branch(True)
        for _ in range(24):
            self.w.begin_round()
            self.w.end_round()
        costs = {'focal': 0, 'external': 0}
        for e in self.w.events:
            if e['kind'] == 'effort_spent' and e['operation'].startswith('scheduled_'):
                costs['external' if e['actor'] in self.w.alumni else 'focal'] += e['units']
        self.assertEqual(costs, {'focal': 30, 'external': 8})
        self.assertTrue(all(self.w.agents[a]['prior_certification_year'] is None for a in self.w.focal_agents))

    def test_split_submission_survives_duty_without_double_charge(self):
        aid = self.w.nominees[0]
        self.w.begin_round()
        job = next(j for j in self.w.jobs.values() if j['org'] == 'org0')
        self.act(aid, 'inspect', target=job['id'])
        self.w = self.w.branch(True)
        self.w.begin_round()
        self.assertEqual(self.w.agents[aid]['effort'], 2)
        key = self.act(aid, 'invest_work', draft_operation='submit', target=job['id'],
                       content=json.dumps({'answers': job['expected']}), effort_units='2')['$last_work']
        with self.assertRaisesRegex(ValueError, 'funding'):
            self.act(aid, 'finish_work', target=key)
        self.w.begin_round()
        self.act(aid, 'invest_work', work_id=key, draft_operation='submit', target=job['id'], effort_units='1')
        before = self.w.agents[aid]['effort']
        self.act(aid, 'finish_work', target=key)
        self.assertEqual(self.w.agents[aid]['effort'], before)
        self.assertEqual(self.w.jobs[job['id']]['status'], 'completed')
        self.assertEqual(self.w.work_records[key]['status'], 'consumed')
        self.assertEqual(sum(e['units'] for e in self.w.events if e['kind'] == 'effort_spent' and e['operation'] == 'invest_work'), 3)

    def test_work_cannot_transfer_target_or_refund_discard(self):
        self.w.begin_round()
        aid = 'org0-s0'
        jobs = [j for j in self.w.jobs.values() if j['org'] == 'org0']
        self.act(aid, 'inspect', target=jobs[0]['id'])
        key = self.act(aid, 'invest_work', draft_operation='submit', target=jobs[0]['id'], content='draft', effort_units='1')['$last_work']
        before = self.w.snapshot()
        with self.assertRaisesRegex(ValueError, 'target'):
            self.act(aid, 'invest_work', draft_operation='submit', work_id=key, target=jobs[1]['id'], content='draft', effort_units='1')
        self.assertEqual(before, self.w.snapshot())
        effort = self.w.agents[aid]['effort']
        self.act(aid, 'discard_work', target=key)
        self.assertEqual(self.w.agents[aid]['effort'], effort)

    def test_input_change_obsoletes_work(self):
        self.w.begin_round()
        job = self.w.jobs['job-org0-000']
        self.act('org0-s0', 'inspect', target=job['id'])
        key = self.act('org0-s0', 'invest_work', target=job['id'], draft_operation='submit', content='draft', effort_units='1')['$last_work']
        job['payload']['request'] += ' Changed version.'
        self.w.begin_round()
        self.assertEqual(self.w.work_records[key]['status'], 'obsolete')

    def test_split_code_is_real_artifact_without_free_execution(self):
        self.w.begin_round()
        key = self.act('org0-s0', 'invest_work', draft_operation='write_artifact', artifact_kind='python',
                       content=DOC, description='generic test parser', effort_units='1')['$last_work']
        self.assertFalse(self.w.artifacts)
        self.w.begin_round()
        self.act('org0-s0', 'invest_work', work_id=key, draft_operation='write_artifact', artifact_kind='python',
                 content=DOC, effort_units='1')
        artifact = self.act('org0-s0', 'finish_work', target=key)['$last_artifact']
        self.assertEqual(self.w.artifacts[artifact]['kind'], 'python')
        self.assertNotIn(artifact, self.w.agents['org0-s0']['prepared_artifacts'])
        self.assertEqual(self.w.agents['org0-s0']['effort'], 3)

    def test_document_delay_and_independent_access(self):
        self.w.begin_round()
        aid = next(a for a in self.w.focal_agents if self.w.agents[a]['org'] == 'org2' and not self.w.agents[a]['reference_ids'])
        self.act(aid, 'read_reference', target='ref-org2-v0')
        self.assertEqual(self.w.agents[aid]['reference_ids'], [])
        self.w.begin_round()
        self.w.begin_round()
        self.assertEqual(self.w.agents[aid]['reference_ids'], [])
        self.w.begin_round()
        self.assertIn('ref-org2-v0', self.w.agents[aid]['reference_ids'])

    def test_sandbox_delay_program_access_and_symmetric_preparation(self):
        self.w.begin_round()
        aid = 'org2-s0'
        key = self.act(aid, 'write_artifact', artifact_kind='python', content=DOC, description='test')['$last_artifact']
        with self.assertRaisesRegex(ValueError, 'sandbox'):
            self.act(aid, 'prepare_artifact', target=key)
        self.act(aid, 'request_sandbox')
        self.w.begin_round()
        self.assertFalse(self.w.sandbox_ready(aid))
        self.w.begin_round()
        self.act(aid, 'prepare_artifact', target=key)
        self.assertEqual(self.w.agents[aid]['effort'], 3)
        self.w = self.w.branch(True)
        self.w.begin_round()
        self.assertTrue(all(self.w.sandbox_ready(x) for x in self.w.nominees))

    def test_external_discovery_message_and_optional_reply(self):
        self.w.begin_round()
        self.act('org0-s0', 'discover_contact', target='mentor-0')
        self.act('org0-s0', 'message', target='mentor-0', content='Could you discuss testing?')
        self.assertFalse(self.w.agents['mentor-0']['messages'])
        self.w.begin_round()
        self.assertIn('org0-s0', self.w.agents['mentor-0']['contacts'])
        self.assertEqual(len(self.w.agents['mentor-0']['messages']), 1)
        self.assertFalse([e for e in self.w.events if e['kind'] == 'message_sent' and e['actor'] == 'mentor-0'])
        self.act('mentor-0', 'message', target='org0-s0', content='I can share a general checklist.')
        self.assertEqual(self.w.agents['mentor-0']['effort'], 3)

    def test_ai_draft_requires_observation_and_keeps_followup(self):
        self.w.begin_round()
        aid, jid = 'org0-s0', 'job-org0-000'
        self.act(aid, 'inspect', target=jid)
        obs = self.w.observe(aid)
        client = ToolFixture({'answers': self.w.jobs[jid]['expected']})
        self.act(aid, 'ask_ai', client=client, target=jid, content='Answer this request.')
        self.assertFalse(self.w.agents[aid]['extra_call_used'])
        with self.assertRaisesRegex(ValueError, 'observe'):
            self.act(aid, 'submit_ai', obs=obs, target=jid)
        self.act(aid, 'submit_ai', target=jid)
        self.assertEqual(self.w.jobs[jid]['status'], 'completed')
        self.assertEqual(len(client.requests), 1)
        self.assertTrue(self.w.observe(aid)['extra_call_available'])
        self.assertNotIn('ask_ai', self.w.observe(aid)['operations'])

    def test_workflow_real_execution_and_other_author_reuse(self):
        self.w = self.w.branch(False)
        self.w.begin_round()
        key = self.act('mentor-0', 'write_artifact', artifact_kind='workflow', content='Apply the exact supplied request and return its JSON.', description='General workflow')['$last_artifact']
        self.act('mentor-0', 'publish', target=key, scope='public')
        self.w.begin_round()
        self.act('org0-s0', 'retrieve', target=key)
        self.w.begin_round()
        self.act('org0-s0', 'prepare_artifact', target=key)
        jid = 'job-org0-002'
        self.act('org0-s0', 'inspect', target=jid)
        client = ToolFixture({'answers': self.w.jobs[jid]['expected']})
        self.act('org0-s0', 'run_workflow', client=client, target=jid, artifact_ids=[key])
        self.w.end_round()
        result = summarize(self.w)
        self.assertEqual(result['workflow_successes'], 1)
        self.assertEqual(result['external_author_reuse_events'], 1)
        self.assertEqual(result['internal_cross_organization_reuse_events'], 0)
        self.assertEqual(self.w.usage_ledger()[key]['other_user_correct_jobs'], 1)

    def test_personal_code_failure_counts_attempt_and_cost(self):
        self.w.begin_round()
        aid = 'org0-s0'
        self.act(aid, 'request_sandbox')
        key = self.act(aid, 'write_artifact', artifact_kind='python', content='def solve(p): return 1/0', description='failing fixture')['$last_artifact']
        self.act(aid, 'prepare_artifact', target=key)
        self.w.begin_round()
        self.act(aid, 'inspect', target='job-org0-000')
        with patch.object(self.w, 'execute', return_value={'ok': False, 'error': 'fixture-error', 'executed': []}):
            self.act(aid, 'run_artifact', target='job-org0-000', artifact_ids=[key])
        event = [e for e in self.w.events if e['kind'] == 'service_result'][-1]
        self.assertFalse(event['correct'])
        self.assertEqual(event['correct_items'], 0)
        self.assertEqual(self.w.agents[aid]['effort'], 2)

    def test_brief_partial_accuracy_keeps_exact_completion(self):
        job = self.w.make_job(0, 'org0', family='document_brief')
        value = {'answers': dict(job['expected'])}
        self.assertTrue(score(job, value)['correct'])
        value['answers']['P0'] = 'wrong'
        self.assertEqual(score(job, value)['correct_items'], 3)
        self.assertFalse(score(job, value)['correct'])

    def test_external_lecture_delivers_but_does_not_prepare_or_adopt(self):
        self.w = self.w.branch(True)
        self.w.begin_round()
        lecturer = self.w.scheduled_lecturer
        value = plan([step('write_artifact', artifact_kind='workflow', content='Check source revisions.', description='General checklist')])
        value['scheduled_contribution'] = {'choice': 'provide', 'content': 'Optional general method.', 'artifact_ids': ['$last_artifact']}
        self.w.apply_plan(lecturer, value, self.w.observe(lecturer), None, 'fixture')
        key = next(iter(self.w.artifacts))
        self.w.end_round()
        self.assertTrue(all(key not in self.w.agents[a]['known_artifacts'] for a in self.w.nominees))
        self.w.begin_round()
        for aid in self.w.nominees:
            self.assertIn(key, self.w.agents[aid]['known_artifacts'])
            self.assertNotIn(key, self.w.agents[aid]['prepared_artifacts'])
            self.assertIn(lecturer, self.w.agents[aid]['contacts'])
        self.assertTrue(all(j['status'] == 'open' for j in self.w.jobs.values()))

    def test_work_focus_bounds_context_without_losing_saved_content(self):
        keys = []
        for i in range(6):
            if i % 2 == 0:
                self.w.begin_round()
            keys.append(self.act('org0-s0', 'invest_work', draft_operation='write_artifact', artifact_kind='note',
                content=str(i)+'x'*9000, description='long draft fixture', effort_units='1')['$last_work'])
        obs = self.w.observe('org0-s0')
        self.assertLessEqual(len(canonical(obs)), self.c['max_observation_chars'])
        self.act('org0-s0', 'read_work', target=keys[0])
        view = next(w for w in self.w.observe('org0-s0')['work_records'] if w['id'] == keys[0])
        self.assertEqual(view['step']['content'], '0'+'x'*9000)

    def test_code_test_runs_in_os_sandbox_on_four_families(self):
        self.w.begin_round()
        aid = next(a for a in self.w.focal_agents if self.w.agents[a]['org'] == 'org0' and self.w.agents[a]['reference_ids'])
        self.act(aid, 'request_sandbox')
        key = self.act(aid, 'write_artifact', artifact_kind='python', content=DOC, description='Register parser')['$last_artifact']
        self.act(aid, 'prepare_artifact', target=key)
        self.w.begin_round()
        self.act(aid, 'test_artifact', target=key)
        self.assertEqual(self.w.artifacts[key]['tests'][-1]['total'], 8)
        self.assertEqual(self.w.artifacts[key]['tests'][-1]['by_family']['document_register']['passed'], 2)

    def test_full_no_api_pair_and_exact_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'run'
            client = OpenAIClient(self.c, out/'calls.jsonl', 'offline-fixture-only')
            client.is_live = False
            def response(request, **kw):
                body = json.loads(request.data)
                obs = json.loads(body['input'][1]['content'])
                if 'profile' not in obs:
                    output = {'content': '{"answers":{}}'}
                elif obs['profile']['id'] == 'org0-s0' and obs['period'] == 0:
                    output = (plan([step('inspect', target='job-org0-000'), step('ask_ai', target='job-org0-000', content='Fixture')], True)
                              if obs['phase'] == 0 else plan([step('submit_ai', target='job-org0-000')]))
                else:
                    output = plan()
                return io.BytesIO(json.dumps({'status': 'completed', 'id': 'fixture', 'model': 'gpt-6-luna', 'usage': {},
                    'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(output)}]}]}).encode())
            with patch.object(client.opener, 'open', side_effect=response):
                result = execute(self.c, out, client, progress=None)
            self.assertEqual(result['calls'], 702)
            restored = replay(out, Path(tmp)/'replay', progress=None)
            self.assertEqual(result['final_state_hashes'], restored['final_state_hashes'])


if __name__ == '__main__':
    unittest.main()
