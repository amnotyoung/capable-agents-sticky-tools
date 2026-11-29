"""Power of the v0.14 amendment tests at 16 blocks. No model/API call.

Uses the frozen generator in simulate_v14_power.py (society outcome model and
block effect) with competing-hypothesis scenarios.

    python3 scripts/simulate_v14_amendment_power.py
"""
import random
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from simulate_v14_power import society, REPS
from analyze_v14_amendment import amendment_tests
from analyze_v14 import page_test

SCENARIOS = {
    'decrease (capability trap)': {'p': (0.50, 0.35, 0.20), 'lam': (1.5, 1.0, 1.0)},
    'inverted U (slack)': {'p': (0.29, 0.65, 0.30), 'lam': (1.0, 1.5, 1.0)},
    'increase (medium, primary)': {'p': (0.29, 0.50, 0.75), 'lam': (1.0, 1.5, 2.0)},
    'none': {'p': (0.29, 0.29, 0.29), 'lam': (1.0, 1.0, 1.0)},
}
BLOCKS = 16


def main():
    rng = random.Random(1412)
    print('blocks', BLOCKS, 'reps', REPS)
    for name, s in SCENARIOS.items():
        hits = {'primary_increase': 0, 'A1_decrease': 0, 'A2_inverted_U': 0, 'A3_L2_minus_L1': 0, 'any_amendment': 0}
        for _ in range(REPS):
            blocks = []
            for _ in range(BLOCKS):
                shift = rng.gauss(0, 0.8)
                blocks.append({lv: {'Y': society(p, lam, shift, rng)} for lv, p, lam in
                               zip(('L0', 'L1', 'L2'), s['p'], s['lam'])})
            hits['primary_increase'] += page_test(blocks)['p_one_sided'] <= 0.05
            rows = {r['id']: r for r in amendment_tests(blocks)}
            hits['A1_decrease'] += rows['A1']['holm_reject']
            hits['A2_inverted_U'] += rows['A2']['reading'] == 'inverted U'
            hits['A3_L2_minus_L1'] += rows['A3']['holm_reject']
            hits['any_amendment'] += any(r['holm_reject'] for r in rows.values())
        print(name, s['p'], {k: round(v / REPS, 2) for k, v in hits.items()}, flush=True)


if __name__ == '__main__':
    main()
