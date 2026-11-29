import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v15 import analyse, accountability_metrics, CONDITIONS


def ev(i, kind, rnd, actor=None, **kw):
    return {'id': f'e{i:06}', 'kind': kind, 'round': rnd, 'actor': actor, **kw}


def write_block(root, seed, y_by_cond):
    folder = root / f'runs/autonomy-v15-seed{seed}'
    for cond in CONDITIONS:
        (folder / cond).mkdir(parents=True)
        events = [ev(0, 'artifact_created', 2, 'mentor-0', artifact_id='t', kind_of_artifact='python')]
        for k in range(y_by_cond[cond]):
            events.append(ev(10 + k, 'service_result', 10, f'org0-s{k}', method='run_artifact', correct=True,
                             on_time=True, contributors=['mentor-0']))
        events.append(ev(99, 'period_budget', 49, 'org0-s0'))
        (folder / cond / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events))
        (folder / cond / 'checkpoint.json').write_text(json.dumps({'jobs': {}}))
    (folder / 'manifest.json').write_text(json.dumps({'status': 'completed'}))
    (folder / 'branch_point.json').write_text(json.dumps({'round': 1, 'focal_agents': ['org0-s0', 'org0-s1', 'org0-s2']}))


class V15AnalysisTests(unittest.TestCase):
    def test_primary_and_secondary_contrasts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for seed in range(4401, 4409):
                write_block(root, seed, {'L2N': 0, 'L2A': 3})
            result = analyse(root, range(4401, 4410))
            self.assertEqual(result['blocks_analysed'], 8)
            self.assertEqual(result['excluded'], [{'seed': 4409, 'status': 'not_run'}])
            self.assertEqual(result['primary']['values'], [3] * 8)
            self.assertAlmostEqual(result['primary']['p_two_sided'], 2 / 256)
            self.assertTrue(result['primary']['reject_at_0.05'])
            self.assertNotIn('secondary', result)
            self.assertEqual(result['descriptive_contrasts']['reuse_events L2A-L2N']['values'], [3] * 8)

    def test_accountability_metrics(self):
        events = [ev(1, 'v15_progress_notice', 6, 'org0-s0'), ev(2, 'v15_notice_missed', 9),
                  ev(3, 'performance_interview', 26, 'org0-s1'),
                  ev(4, 'decision_flow_stopped', 5, 'org0-s0', remaining_effort=3),
                  ev(5, 'service_result', 7, 'org0-s0', correct=True, on_time=False)]
        m = accountability_metrics(events, 2, {'org0-s0', 'org0-s1'})
        self.assertEqual(m, {'notices_sent': 1, 'notices_missed': 1, 'interviews': 1, 'unused_effort': 3, 'correct_late': 1})


if __name__ == '__main__':
    unittest.main()
