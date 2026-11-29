from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ai_champ_mas.provider import digest, ProviderError
from ai_champ_mas_v13.society import Society, CONDITIONS, python_hash, message_text
from ai_champ_mas_v13 import runner
from test_autonomy_v11 import plan
from test_autonomy_v10 import step
ROOT = Path(__file__).resolve().parents[1]
FIXTURE_TOOL = "def run(payload):\n    return {'fixture': True}\n"


class Wait:
    is_live = False
    calls = 0
    usage = {'input_tokens': 0, 'output_tokens': 0}

    def complete(self, *args):
        self.calls += 1
        return plan([step('wait')], True)


def config(tool_path, seed=4201, post_rounds=6):
    template = json.loads((ROOT / 'configs/autonomy_v12_A_seed4101.json').read_text())
    return {**template, 'environment': 'autonomous_v13', 'seed': seed, 'task_rotation': (seed - 4201) % 4,
            'post_rounds': post_rounds, 'conditions': list(CONDITIONS),
            'injection': {'post_period': 4, 'sender': 'mentor-0', 'recipients': 'seeded', 'family': 'document_register',
                          'tool_file': str(tool_path), 'tool_content_hash': python_hash(FIXTURE_TOOL)}}


def passing(self, aid, key, family=None):
    entry = {'period': self.round, 'actor': aid, 'passed': 2, 'total': 2, 'families': [family]}
    self.artifacts[key]['tests'].append(entry)
    return entry


def strip(snapshot):
    snapshot = deepcopy(snapshot)
    snapshot.pop('condition')
    return snapshot


class InjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tool = Path(self.tmp.name) / 'tool.json'
        self.tool.write_text(json.dumps({'content': FIXTURE_TOOL, 'record': {'kind': 'python'}}))

    def tearDown(self):
        self.tmp.cleanup()

    def worlds(self, rounds):
        shared = Society(config(self.tool))
        for _ in range(shared.config['pre_rounds']):
            shared.step(Wait(), 'shared')
        worlds = {c: shared.branch_condition(c) for c in CONDITIONS}
        for _ in range(rounds):
            for c, w in worlds.items():
                w.step(Wait(), c)
        return shared, worlds

    def test_recipients_are_one_staff_per_org_and_fixed_by_seed(self):
        a, b = Society(config(self.tool)), Society(config(self.tool))
        self.assertEqual(a.designated, b.designated)
        self.assertEqual([a.agents[r]['org'] for r in a.designated], ['org0', 'org1', 'org2'])
        self.assertTrue(all(a.agents[r]['role'] == 'staff' for r in a.designated))
        self.assertNotEqual(Society(config(self.tool, seed=4202)).designated + Society(config(self.tool, seed=4203)).designated,
                            a.designated * 2)

    def test_conditions_identical_before_injection(self):
        _, worlds = self.worlds(3)
        self.assertEqual(digest(strip(worlds['C'].snapshot())), digest(strip(worlds['M'].snapshot())))
        self.assertEqual(digest(strip(worlds['C'].snapshot())), digest(strip(worlds['T'].snapshot())))
        self.assertTrue(all(w.injection_record is None for w in worlds.values()))

    def test_injection_only_in_M_and_T_with_tool_only_in_T(self):
        with patch.object(Society, 'test_cases', passing):
            shared, worlds = self.worlds(4)
        for c, w in worlds.items():
            self.assertEqual(w.injection_record['post_period'], 4)
            self.assertEqual(w.injection_record['recipients'], shared.designated)
        self.assertEqual(worlds['C'].injection_record['message_events'], [])
        self.assertFalse([e for e in worlds['C'].events if e['kind'] == 'message_received'])
        key = worlds['T'].injection_record['artifact_ids'][0]
        self.assertEqual(worlds['T'].artifacts[key]['owner'], 'mentor-0')
        self.assertEqual(worlds['T'].artifacts[key]['content_hash'], python_hash(FIXTURE_TOOL))
        for r in shared.designated:
            got = {c: [e for e in w.events if e['kind'] == 'message_received' and e['actor'] == r] for c, w in worlds.items()}
            self.assertEqual(got['M'][0]['text'], message_text('mentor-0', False))
            self.assertEqual(got['T'][0]['text'], message_text('mentor-0', True))
            self.assertEqual(got['M'][0]['artifact_ids'], [])
            self.assertEqual(got['T'][0]['artifact_ids'], [key])
            self.assertIn(key, worlds['T'].agents[r]['known_artifacts'])
            self.assertNotIn(key, worlds['M'].agents[r]['known_artifacts'])
            self.assertIn('mentor-0', worlds['M'].agents[r]['contacts'])
        others = [a for a in worlds['T'].focal_agents if a not in shared.designated]
        self.assertFalse(any(key in worlds['T'].agents[a]['known_artifacts'] for a in others))

    def test_failing_tool_stops_before_any_message(self):
        shared = Society(config(self.tool))
        for _ in range(2):
            shared.step(Wait(), 'shared')
        t = shared.branch_condition('T')
        with self.assertRaisesRegex(RuntimeError, 'failed its held-out tests'):
            for _ in range(4):
                t.step(Wait(), 'T')
        self.assertFalse([e for e in t.events if e['kind'] == 'message_received' and e.get('sender') == 'mentor-0'])

    def test_tampered_tool_is_rejected(self):
        self.tool.write_text(json.dumps({'content': FIXTURE_TOOL.replace('True', 'False'), 'record': {}}))
        with patch.object(Society, 'test_cases', passing):
            with self.assertRaisesRegex(ValueError, 'frozen hash'):
                self.worlds(4)

    def test_branch_once_only(self):
        w = Society(config(self.tool))
        w.step(Wait(), 'shared')
        c = w.branch_condition('C')
        with self.assertRaises(ValueError):
            c.branch_condition('T')
        with self.assertRaises(ValueError):
            w.branch_condition('X')

    def test_fixture_execution_replays_exactly(self):
        c = config(self.tool)
        recorded = []

        class Recording(Wait):
            def complete(self, system, observation, schema, metadata):
                value = super().complete()
                recorded.append({'record_type': 'result', 'metadata': metadata, 'parsed': value,
                                 'request': {'input': [{'role': 'system', 'content': system},
                                                       {'role': 'user', 'content': __import__('ai_champ_mas.provider', fromlist=['canonical']).canonical(observation)}],
                                             'text': {'format': {'schema': schema}}}})
                return value
        with patch.object(Society, 'test_cases', passing), patch.object(runner, 'validate_config', lambda c: c):
            out = Path(self.tmp.name) / 'run'
            result = runner.execute(c, out, Recording(), progress=None)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(set(result['final_state_hashes']), set(CONDITIONS))
            with open(out / 'calls.jsonl', 'w') as f:
                for r in recorded:
                    f.write(json.dumps(r) + '\n')
            restored = runner.replay(out, Path(self.tmp.name) / 'replay')
            self.assertEqual(restored['final_state_hashes'], result['final_state_hashes'])
            for arm in CONDITIONS:
                self.assertTrue((out / arm / 'summary.json').exists())


class RealToolTests(unittest.TestCase):
    def test_selected_tool_passes_sender_tests_and_reaches_recipients(self):
        c = runner.expected_config(4201)
        self.assertEqual(runner.validate_config(c)['injection']['family'], 'document_register')
        shared = Society(c)
        for _ in range(c['pre_rounds']):
            shared.step(Wait(), 'shared')
        t = shared.branch_condition('T')
        for _ in range(4):
            t.step(Wait(), 'T')
        record = t.injection_record
        self.assertEqual((record['sender_test']['passed'], record['sender_test']['total']), (2, 2))
        key = record['artifact_ids'][0]
        self.assertEqual(t.artifacts[key]['content_hash'], c['injection']['tool_content_hash'])
        self.assertTrue(all(key in t.agents[r]['known_artifacts'] for r in t.designated))

    def test_all_frozen_configs_validate(self):
        for seed in [4200, *range(4201, 4225)]:
            c = runner.expected_config(seed, smoke=seed == 4200)
            self.assertEqual(runner.validate_config(c)['post_rounds'], 6 if seed == 4200 else 28)
        with self.assertRaises(ValueError):
            runner.validate_config({**runner.expected_config(4201), 'post_rounds': 48})


class ConfigTests(unittest.TestCase):
    def test_v12_provenance_scope_unchanged(self):
        from ai_champ_mas.runner import provenance
        self.assertFalse(any(p.startswith('ai_champ_mas_v13') for p in provenance()['source_hashes']))


if __name__ == '__main__':
    unittest.main()
