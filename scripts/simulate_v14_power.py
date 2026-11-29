"""Power simulation for the v0.14 Page trend test. No model/API call.

Society outcome = internal staff with >=1 reuse (0-12). Generated as
any-reuse ~ Bernoulli(logistic(logit(p_level) + block_effect)), and given any,
count = 1 + Poisson(lam_level), capped at 12. Block effect ~ Normal(0, 0.8)
shared by the three levels. L0 anchors on v0.12 discovery N societies
(6/21 with reuse, 12 reusers in total, about 2 per reusing society).

    python3 scripts/simulate_v14_power.py
"""
import math
import random
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_v14 import page_test

SCENARIOS = {
    'small':  {'p': (0.29, 0.40, 0.55), 'lam': (1.0, 1.0, 1.5)},
    'medium': {'p': (0.29, 0.50, 0.75), 'lam': (1.0, 1.5, 2.0)},
    'large':  {'p': (0.29, 0.70, 0.95), 'lam': (1.0, 2.0, 3.0)},
    'none':   {'p': (0.29, 0.29, 0.29), 'lam': (1.0, 1.0, 1.0)},
}
BLOCKS = (8, 12, 16)
REPS = 500


def logit(p):
    return math.log(p / (1 - p))


def poisson(lam, rng):
    k, t, limit = 0, rng.random(), math.exp(-lam)
    while t > limit:
        k += 1
        t *= rng.random()
    return k


def society(p, lam, shift, rng):
    q = 1 / (1 + math.exp(-(logit(p) + shift)))
    return 0 if rng.random() >= q else min(12, 1 + poisson(lam, rng))


def power(scenario, n, rng):
    hits = 0
    for _ in range(REPS):
        blocks = []
        for _ in range(n):
            shift = rng.gauss(0, 0.8)
            blocks.append({lv: {'Y': society(p, lam, shift, rng)} for lv, p, lam in
                           zip(('L0', 'L1', 'L2'), scenario['p'], scenario['lam'])})
        hits += page_test(blocks)['p_one_sided'] <= 0.05
    return hits / REPS


def main():
    rng = random.Random(14)
    print('blocks', BLOCKS)
    for name, s in SCENARIOS.items():
        print(name, s['p'], [round(power(s, n, rng), 2) for n in BLOCKS], flush=True)


if __name__ == '__main__':
    main()
