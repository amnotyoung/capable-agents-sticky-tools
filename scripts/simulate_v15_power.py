"""Power of the v0.15 primary contrast (L2A - L2N). No model/API call.

Uses the v0.14 society outcome generator (any-reuse Bernoulli with a shared block
effect, then 1 + Poisson reusers). Exact sign-flip, two-sided 0.05.

    python3 scripts/simulate_v15_power.py
"""
import random
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from simulate_v14_power import society, REPS
from analyze_v13 import sign_flip_p

# probability of any reuse in L0N, L2N, L0A, L2A; lam is the extra-reuser mean in each
SCENARIOS = {
    'none':   {'p': (0.29, 0.35, 0.29, 0.35), 'lam': (1.0, 1.0, 1.0, 1.0)},
    'small':  {'p': (0.29, 0.35, 0.32, 0.50), 'lam': (1.0, 1.0, 1.0, 1.2)},
    'medium': {'p': (0.29, 0.35, 0.35, 0.65), 'lam': (1.0, 1.0, 1.0, 1.5)},
    'large':  {'p': (0.29, 0.35, 0.40, 0.85), 'lam': (1.0, 1.0, 1.0, 2.0)},
}
BLOCKS = (16, 24, 32, 40)


def main():
    rng = random.Random(15)
    print('blocks', BLOCKS, 'reps', REPS)
    for name, s in SCENARIOS.items():
        out = []
        for n in BLOCKS:
            hits = 0
            for _ in range(REPS):
                diffs = []
                for _ in range(n):
                    shift = rng.gauss(0, 0.8)
                    y = [society(p, lam, shift, rng) for p, lam in zip(s['p'], s['lam'])]
                    diffs.append(y[3] - y[1])
                hits += sign_flip_p(diffs) <= 0.05
            out.append(round(hits / REPS, 2))
        print(name, 'L2N', s['p'][1], 'L2A', s['p'][3], out, flush=True)


if __name__ == '__main__':
    main()
