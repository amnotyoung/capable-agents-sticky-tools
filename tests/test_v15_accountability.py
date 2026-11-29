import json
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from ai_champ_mas.provider import canonical
from ai_champ_mas_v14.society import Society as V14
from ai_champ_mas_v15.society import Society, CONDITIONS, NOTIFY
from ai_champ_mas_v15 import runner
from test_autonomy_v11 import plan
from test_autonomy_v10 import step
ROOT = Path(__file__).resolve().parents[1]


class Wait:
    is_live = False
    calls = 0
    usage = {'input_tokens': 0, 'output_tokens': 0}

    def __init__(self):
        self.schemas = Counter()

    def complete(self, system, observation, schema, metadata):
        self.calls += 1
        ops = schema['properties']['plan']['items']['properties']['operation']['enum']
        self.schemas[(metadata['arm'], NOTIFY in ops)] += 1
        return plan([step('wait')], True)


def shared(seed=4401):
    c = runner.expected_config(seed)
    w = Society(c)
    for _ in range(c['pre_rounds']):
        w.step(Wait(), 'shared')
    return c, w


def advance(w, arm, n, client=None):
    client = client or Wait()
    for _ in range(n):
        w.step(client, arm)
    return client


class AccountabilityTests(unittest.TestCase):
    def test_no_accountability_arms_equal_v14(self):
        c = runner.expected_config(4401)
        old, new = V14(c), Society(c)
        for _ in range(c['pre_rounds']):
            old.step(Wait(), 'shared')
            new.step(Wait(), 'shared')
        for level in ('L0', 'L2'):
            a, b = old.branch_level(level), new.branch_condition(level + 'N')
            for _ in range(6):
                a.step(Wait(), level)
                b.step(Wait(), level)
                self.assertEqual(a.events, b.events)
                for aid in a.agents:
                    self.assertEqual(a.observe(aid), b.observe(aid))

    def test_notify_only_offered_and_scheduled_in_accountable_arms(self):
        c, w = shared()
        client = Wait()
        for cond in CONDITIONS:
            advance(w.branch_condition(cond), cond, 1, client)
        for (arm, has_notify), n in client.schemas.items():
            self.assertEqual(has_notify, arm.endswith('A'), arm)
        a = w.branch_condition('L2A')
        n = w.branch_condition('L2N')
        self.assertIn('accountability', a.observe('org0-s0'))
        self.assertIn(NOTIFY, a.observe('org0-s0')['operations'])
        self.assertNotIn('accountability', a.observe('mentor-0'))
        self.assertNotIn('accountability', n.observe('org0-s0'))
        self.assertNotIn(NOTIFY, n.observe('org0-s0')['operations'])

    def test_notices_missed_and_sent(self):
        c, w = shared()
        a = w.branch_condition('L2A')
        a.begin_round()
        before = len(a.events)
        a.apply_plan('org0-s0', plan([step(NOTIFY)], True), a.observe('org0-s0'), Wait(), 'L2A')
        self.assertFalse(a.events[-1]['accepted'])
        self.assertIn('past its deadline', a.events[-1]['reason'])
        a.end_round()
        advance(a, 'L2A', 12)
        self.assertGreaterEqual(a.notice_state['org0']['missed'], 1)
        self.assertTrue(any(e['kind'] == 'v15_notice_missed' for e in a.events))
        a.begin_round()
        effort = a.agents['org0-s0']['effort']
        a.apply_plan('org0-s0', plan([step(NOTIFY)], True), a.observe('org0-s0'), Wait(), 'L2A')
        self.assertTrue(a.events[-1]['accepted'])
        self.assertEqual(a.agents['org0-s0']['effort'], effort - 1)
        self.assertEqual(a.notice_state['org0']['notices'], 1)
        self.assertEqual(a.notice_state['org0']['last_notice'], a.round)

    def test_evaluation_grades_and_interview(self):
        c, w = shared()
        a = w.branch_condition('L0A')
        advance(a, 'L0A', 24)
        self.assertEqual(len(a.evaluations), 1)
        grades = Counter(g['grade'] for g in a.evaluations[0]['grades'].values())
        self.assertEqual(grades, Counter({'middle': 6, 'highest': 2, 'lowest': 1}))
        lowest = next(aid for aid, g in a.evaluations[0]['grades'].items() if g['grade'] == 'lowest')
        self.assertEqual(sum(e['kind'] == 'performance_grade_received' for e in a.events), 9)
        obs = a.observe(lowest)['accountability']
        self.assertEqual(obs['your_evaluations'][0]['grade'], 'lowest')
        self.assertEqual(obs['next_evaluation_post_period'], 48)
        advance(a, 'L0A', 1)
        interviews = [e for e in a.events if e['kind'] == 'performance_interview']
        self.assertEqual([e['actor'] for e in interviews], [lowest])

    def test_score_counts_method_neutral_correct_work(self):
        c, w = shared()
        a = w.branch_condition('L0A')
        advance(a, 'L0A', 2)
        base = a.work_record('org0-s0')
        for method, on_time in [('submit', True), ('run_artifact', True), ('submit_ai', False)]:
            a.emit('service_result', 'org0-s0', method=method, correct=True, on_time=on_time, job_id='x', contributors=['org0-s0'])
        a.emit('service_result', 'org0-s0', method='submit', correct=False, on_time=True, job_id='y', contributors=['org0-s0'])
        rec = a.work_record('org0-s0')
        self.assertEqual(rec['correct_on_time'] - base['correct_on_time'], 2)
        self.assertEqual(rec['correct_late'] - base['correct_late'], 1)

    def test_configs_validate(self):
        for seed in [runner.SMOKE_SEED, *runner.MATRIX_SEEDS]:
            cfg = runner.expected_config(seed, smoke=seed == runner.SMOKE_SEED)
            self.assertEqual(runner.validate_config(cfg)['conditions'], ['L2N', 'L2A'])
        with self.assertRaises(ValueError):
            runner.validate_config({**runner.expected_config(4401), 'post_rounds': 24})

    def test_fixture_execution_replays_exactly(self):
        c = runner.expected_config(runner.SMOKE_SEED, smoke=True)
        recorded = []

        class Recording(Wait):
            def complete(self, system, observation, schema, metadata):
                value = super().complete(system, observation, schema, metadata)
                recorded.append({'record_type': 'result', 'metadata': metadata, 'parsed': value,
                                 'request': {'input': [{'role': 'system', 'content': system},
                                                       {'role': 'user', 'content': canonical(observation)}],
                                             'text': {'format': {'schema': schema}}}})
                return value
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'run'
            result = runner.execute(c, out, Recording(), progress=None)
            self.assertEqual(set(result['final_state_hashes']), {'L2N', 'L2A'})
            with open(out / 'calls.jsonl', 'w') as f:
                for r in recorded:
                    f.write(json.dumps(r) + '\n')
            restored = runner.replay(out, Path(tmp) / 'replay')
            self.assertEqual(restored['final_state_hashes'], result['final_state_hashes'])

    def test_v12_provenance_scope_unchanged(self):
        from ai_champ_mas.runner import provenance
        self.assertFalse(any(p.startswith('ai_champ_mas_v15') for p in provenance()['source_hashes']))


if __name__ == '__main__':
    unittest.main()
