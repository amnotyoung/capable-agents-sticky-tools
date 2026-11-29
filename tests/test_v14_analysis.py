import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v14 import page_test, midranks, level_metrics, analyse

FOCAL = {'org0-s0', 'org0-s1', 'org1-s0'}


def blk(*ys):
    return {lv: {'Y': y} for lv, y in zip(('L0', 'L1', 'L2'), ys)}


def ev(i, kind, rnd, actor=None, **kw):
    return {'id': f'e{i:06}', 'kind': kind, 'round': rnd, 'actor': actor, **kw}


class AnalysisTests(unittest.TestCase):
    def test_midranks(self):
        self.assertEqual(midranks([0, 0, 2]), [1.5, 1.5, 3.0])
        self.assertEqual(midranks([3, 1, 2]), [3.0, 1.0, 2.0])

    def test_page_exact(self):
        self.assertAlmostEqual(page_test([blk(0, 1, 2)])['p_one_sided'], 1 / 6)
        self.assertAlmostEqual(page_test([blk(0, 1, 2)] * 3)['p_one_sided'], 1 / 216)
        self.assertEqual(page_test([blk(1, 1, 1)] * 4)['p_one_sided'], 1.0)
        self.assertGreater(page_test([blk(2, 1, 0)] * 3)['p_one_sided'], 0.9)

    def test_reuse_rule_window_and_focal_only(self):
        post_start = 2
        events = [ev(0, 'artifact_created', 3, 'mentor-0', artifact_id='t', kind_of_artifact='python'),
                  ev(1, 'service_result', 5, 'org0-s0', method='run_artifact', correct=True, contributors=['mentor-0']),
                  ev(2, 'service_result', 6, 'org0-s0', method='run_artifact', correct=True, contributors=['mentor-0']),
                  ev(3, 'service_result', 7, 'org0-s1', method='run_artifact', correct=False, contributors=['mentor-0']),
                  ev(4, 'service_result', 8, 'org1-s0', method='run_artifact', correct=True, contributors=['org1-s0']),
                  ev(5, 'service_result', 9, 'mentor-1', method='run_artifact', correct=True, contributors=['mentor-0']),
                  ev(6, 'service_result', 49, 'org0-s1', method='run_artifact', correct=True, contributors=['mentor-0']),
                  ev(7, 'service_result', 51, 'org1-s0', method='run_artifact', correct=True, contributors=['mentor-0']),
                  ev(8, 'message_received', 4, 'org0-s1', artifact_ids=['t'])]
        m = level_metrics(events, post_start, FOCAL)
        self.assertEqual(m['Y'], 2)            # org0-s0 at post 4, org0-s1 at post 48; round 51 (post 50) excluded
        self.assertEqual(m['first_reuse_post_periods'], [4, 48])
        self.assertEqual(m['Y24'], 1)
        self.assertEqual(m['self_use_events'], 1)
        self.assertEqual(m['direct_deliveries'], 1)

    def test_incomplete_blocks_are_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stopped = root / 'runs/autonomy-v14-seed4302'
            stopped.mkdir(parents=True)
            (stopped / 'manifest.json').write_text(json.dumps({'status': 'incomplete'}))
            result = analyse(root, [4301, 4302])
            self.assertEqual(result['blocks_analysed'], 0)
            self.assertEqual([x['status'] for x in result['excluded']], ['not_run', 'incomplete'])


if __name__ == '__main__':
    unittest.main()
