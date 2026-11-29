from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v14_amendment import amendment_tests


def blk(*ys):
    return {lv: {'Y': y} for lv, y in zip(('L0', 'L1', 'L2'), ys)}


class AmendmentTests(unittest.TestCase):
    def test_decreasing_trend_is_detected(self):
        rows = {r['id']: r for r in amendment_tests([blk(3, 2, 0)] * 8)}
        self.assertAlmostEqual(rows['A1']['p'], (1 / 6) ** 8)
        self.assertTrue(rows['A1']['holm_reject'])
        self.assertTrue(rows['A3']['holm_reject'])

    def test_inverted_u_reading(self):
        rows = {r['id']: r for r in amendment_tests([blk(0, 3, 1)] * 8)}
        self.assertTrue(rows['A2']['holm_reject'])
        self.assertEqual(rows['A2']['reading'], 'inverted U')
        self.assertGreater(rows['A1']['p'], 0.05)

    def test_increasing_trend_rejects_nothing_in_amendment(self):
        rows = amendment_tests([blk(0, 1, 2)] * 8)
        self.assertFalse(any(r['id'] in ('A1',) and r['holm_reject'] for r in rows))
        self.assertEqual({r['id']: r['reading'] for r in rows if 'reading' in r}['A2'], 'inconclusive')

    def test_flat_outcome_is_inconclusive(self):
        rows = amendment_tests([blk(1, 1, 1)] * 8)
        self.assertFalse(any(r['holm_reject'] for r in rows))


if __name__ == '__main__':
    unittest.main()
