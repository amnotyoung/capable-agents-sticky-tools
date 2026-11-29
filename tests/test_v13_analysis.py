import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v13 import arm_metrics, sign_flip_p, holm, contrast, analyse


def ev(i, kind, rnd, actor=None, **kw):
    return {'id': f'e{i:06}', 'kind': kind, 'round': rnd, 'actor': actor, **kw}


def arm(reuse_round=None, recipient='org0-s1', injected=True, extra=()):
    # post_start = 2, injection at round 5 (post period 4)
    events = [ev(0, 'artifact_created', 5, 'mentor-0', artifact_id='t', kind_of_artifact='python'),
              ev(1, 'v13_injection', 5, None, round=5, post_period=4, message_events=['e000002'] if injected else []),
              ev(3, 'message_received', 5, recipient, source_event='e000002', artifact_ids=['t'])]
    if reuse_round is not None:
        events.append(ev(4, 'service_result', reuse_round, recipient, method='run_artifact', correct=True,
                         contributors=['mentor-0']))
    events.append(ev(5, 'service_result', 29, 'org2-s0', method='submit', correct=True, contributors=['org2-s0']))
    events.extend(extra)
    for e in events:
        if e['kind'] == 'v13_injection':
            e['round'] = 5
    return events


class AnalysisTests(unittest.TestCase):
    def test_exact_sign_flip(self):
        self.assertAlmostEqual(sign_flip_p([1] * 8), 2 / 256)
        self.assertEqual(sign_flip_p([0, 0, 0]), 1.0)
        self.assertAlmostEqual(sign_flip_p([2, -1]), 1.0)
        self.assertAlmostEqual(sign_flip_p([2, 1]), 0.5)

    def test_window_and_reuse_rule(self):
        designated = ['org0-s1', 'org1-s0', 'org2-s2']
        self.assertEqual(arm_metrics(arm(10), designated)['Y'], 1)
        self.assertEqual(arm_metrics(arm(4), designated)['Y'], 0)      # post period 3: before injection
        self.assertEqual(arm_metrics(arm(29), designated)['Y'], 1)     # post period 28: last in window
        self.assertEqual(arm_metrics(arm(30), designated)['Y'], 0)     # post period 29: outside
        self_use = arm(None, extra=[ev(9, 'service_result', 10, 'org0-s1', method='run_artifact', correct=True,
                                       contributors=['org0-s1'])])
        self.assertEqual(arm_metrics(self_use, designated)['Y'], 0)
        wrong = arm(None, extra=[ev(9, 'service_result', 10, 'org0-s1', method='run_artifact', correct=False,
                                    contributors=['mentor-0'])])
        self.assertEqual(arm_metrics(wrong, designated)['Y'], 0)
        spill = arm(None, extra=[ev(9, 'service_result', 10, 'org1-s1', method='run_artifact', correct=True,
                                    contributors=['mentor-0'])])
        m = arm_metrics(spill, designated)
        self.assertEqual((m['Y'], m['other_reusers']), (0, 1))

    def test_injected_message_is_not_counted_as_endogenous(self):
        designated = ['org0-s1']
        self.assertEqual(arm_metrics(arm(10), designated)['endogenous_deliveries_to_designated'], 0)
        natural = arm(None, injected=False)
        self.assertEqual(arm_metrics(natural, designated)['endogenous_deliveries_to_designated'], 1)

    def test_holm_over_secondary(self):
        rows = holm([{'p_two_sided': 0.01}, {'p_two_sided': 0.04}])
        self.assertTrue(rows[0]['holm_reject'])
        self.assertTrue(rows[1]['holm_reject'])
        rows = holm([{'p_two_sided': 0.03}, {'p_two_sided': 0.04}])
        self.assertFalse(rows[0]['holm_reject'])
        self.assertFalse(rows[1]['holm_reject'])

    def test_incomplete_blocks_are_excluded_not_imputed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done = root / 'runs/autonomy-v13-seed4201'
            for c, r in [('C', None), ('M', None), ('T', 12)]:
                (done / c).mkdir(parents=True)
                (done / c / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in arm(r)))
            (done / 'manifest.json').write_text(json.dumps({'status': 'completed',
                                                            'designated_recipients': ['org0-s1', 'org1-s0', 'org2-s2']}))
            stopped = root / 'runs/autonomy-v13-seed4202'
            stopped.mkdir(parents=True)
            (stopped / 'manifest.json').write_text(json.dumps({'status': 'incomplete'}))
            result = analyse(root, [4201, 4202, 4203])
            self.assertEqual(result['blocks_analysed'], 1)
            self.assertEqual([x['status'] for x in result['excluded']], ['incomplete', 'not_run'])
            self.assertEqual(result['primary']['differences'], [1])
            self.assertEqual(result['primary']['reading'], 'inconclusive (not evidence of no effect)')


if __name__ == '__main__':
    unittest.main()
