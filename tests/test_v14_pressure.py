import json
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from ai_champ_mas.autonomy_v12 import Society as V12
from ai_champ_mas.provider import canonical, digest
from ai_champ_mas_v14.society import Society, LEVELS, DEMAND_TEXT, BASE_DEMAND_TEXT
from ai_champ_mas_v14 import runner
from test_autonomy_v11 import plan
from test_autonomy_v10 import step
ROOT = Path(__file__).resolve().parents[1]


class Wait:
    is_live = False
    calls = 0
    usage = {'input_tokens': 0, 'output_tokens': 0}

    def complete(self, *args):
        self.calls += 1
        return plan([step('wait')], True)


def worlds(post_rounds, seed=4301):
    c = runner.expected_config(seed)
    shared = Society(c)
    for _ in range(c['pre_rounds']):
        shared.step(Wait(), 'shared')
    ws = {lv: shared.branch_level(lv) for lv in LEVELS}
    for _ in range(post_rounds):
        for lv, w in ws.items():
            w.step(Wait(), lv)
    return shared, ws


def arrivals(w):
    per_round = Counter()
    for e in w.events:
        if e['kind'] == 'service_request_arrived' and e['round'] >= w.post_start and e['org'] == 'org0':
            per_round[e['round']] += 1
    return [per_round[r] for r in sorted(per_round)]


class PressureTests(unittest.TestCase):
    def test_L0_is_identical_to_v12_cell_A_arm_N(self):
        c = runner.expected_config(4301)
        old = V12(c)
        new = Society(c)
        for _ in range(c['pre_rounds']):
            old.step(Wait(), 'shared')
            new.step(Wait(), 'shared')
        old_n, new_l0 = old.branch(False), new.branch_level('L0')
        for _ in range(5):
            old_n.step(Wait(), 'N')
            new_l0.step(Wait(), 'N')
            self.assertEqual(old_n.events, new_l0.events)
            for aid in old_n.agents:
                self.assertEqual(old_n.observe(aid), new_l0.observe(aid))

    def test_arrivals_match_levels_after_branch_only(self):
        shared, ws = worlds(6)
        pre = [e for e in shared.events if e['kind'] == 'service_request_arrived' and e['org'] == 'org0']
        self.assertEqual(len(pre), 2 * shared.config['pre_rounds'])
        self.assertEqual(arrivals(ws['L0']), [2] * 6)
        self.assertEqual(arrivals(ws['L1']), [4, 5, 4, 5, 4, 5])
        self.assertEqual(arrivals(ws['L2']), [6] * 6)

    def test_levels_share_the_pre_branch_state(self):
        shared, ws = worlds(0)
        hashes = set()
        for w in ws.values():
            s = w.snapshot()
            s.pop('level')
            hashes.add(digest(s))
        self.assertEqual(len(hashes), 1)

    def test_demand_text_tells_agents_the_true_rate(self):
        _, ws = worlds(1)
        aid = 'org0-s0'
        self.assertEqual(ws['L0'].observe(aid)['resources']['future_demand'], BASE_DEMAND_TEXT)
        self.assertEqual(ws['L1'].observe(aid)['resources']['future_demand'], DEMAND_TEXT['L1'])
        self.assertEqual(ws['L2'].observe(aid)['resources']['future_demand'], DEMAND_TEXT['L2'])
        rates = {lv: {r['expected_new_requests_per_period'] for r in w.observe(aid).get('organization_workloads', [])}
                 for lv, w in ws.items()}
        for lv, expected in [('L1', {4.5}), ('L2', {6.0})]:
            if rates[lv]:
                self.assertEqual(rates[lv], expected)

    def test_branch_once_only(self):
        w = Society(runner.expected_config(4301))
        w.step(Wait(), 'shared')
        b = w.branch_level('L1')
        with self.assertRaises(ValueError):
            b.branch_level('L2')
        with self.assertRaises(ValueError):
            w.branch_level('L9')

    def test_configs_validate(self):
        for seed in [runner.SMOKE_SEED, *runner.MATRIX_SEEDS]:
            c = runner.expected_config(seed, smoke=seed == runner.SMOKE_SEED)
            self.assertEqual(runner.validate_config(c)['seed'], seed)
        with self.assertRaises(ValueError):
            runner.validate_config({**runner.expected_config(4301), 'post_rounds': 24})

    def test_fixture_execution_replays_exactly(self):
        c = runner.expected_config(runner.SMOKE_SEED, smoke=True)
        recorded = []

        class Recording(Wait):
            def complete(self, system, observation, schema, metadata):
                value = super().complete()
                recorded.append({'record_type': 'result', 'metadata': metadata, 'parsed': value,
                                 'request': {'input': [{'role': 'system', 'content': system},
                                                       {'role': 'user', 'content': canonical(observation)}],
                                             'text': {'format': {'schema': schema}}}})
                return value
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'run'
            result = runner.execute(c, out, Recording(), progress=None)
            self.assertEqual(result['status'], 'completed')
            with open(out / 'calls.jsonl', 'w') as f:
                for r in recorded:
                    f.write(json.dumps(r) + '\n')
            restored = runner.replay(out, Path(tmp) / 'replay')
            self.assertEqual(restored['final_state_hashes'], result['final_state_hashes'])

    def test_v12_provenance_scope_unchanged(self):
        from ai_champ_mas.runner import provenance
        self.assertFalse(any(p.startswith('ai_champ_mas_v14') for p in provenance()['source_hashes']))


if __name__ == '__main__':
    unittest.main()
