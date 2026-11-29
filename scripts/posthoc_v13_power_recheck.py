"""POST HOC: recheck of the v0.13 power values shown in Figure 3C of the manuscript. No model/API call.

Written on 2026-11-28 during manuscript review. It changes no frozen file. The data model is the one of the
frozen scripts/simulate_v13_power.py (beta-binomial clustering within a society, k = 3 designated recipients,
ICC 0.3, 24 blocks, block-paired T - C difference). Two things differ from the frozen script:

  * the two-sided sign-flip p-value is always computed exactly (the frozen script switches to a Monte Carlo
    p-value above 14 non-tied blocks);
  * 20,000 replicates per point instead of 400, and a grid that also covers p_T = 0.10, 0.20, 0.30 and p_C = 0.05.

    python3 scripts/posthoc_v13_power_recheck.py

Output of this file (seed 1), rounded to two decimals, is what paper/build_manuscript_assets.py plots:

    p_C 0.03  [0.14, 0.42, 0.67, 0.85, 0.94, 0.98]
    p_C 0.05  [0.07, 0.26, 0.49, 0.71, 0.86, 0.94]
"""

import random

BLOCKS, RECIPIENTS, ICC, REPLICATES = 24, 3, 0.3, 20000
P_T = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35)
P_C = (0.03, 0.05)


def society(p):
    a, b = p * (1 - ICC) / ICC, (1 - p) * (1 - ICC) / ICC
    q = random.betavariate(a, b)
    return sum(random.random() < q for _ in range(RECIPIENTS))


def exact_p(diffs):
    nonzero = [d for d in diffs if d]
    if not nonzero:
        return 1.0
    observed, dist = abs(sum(nonzero)), {0: 1}
    for d in nonzero:
        new = {}
        for total, count in dist.items():
            new[total + d] = new.get(total + d, 0) + count
            new[total - d] = new.get(total - d, 0) + count
        dist = new
    return sum(count for total, count in dist.items() if abs(total) >= observed) / 2 ** len(nonzero)


def power(p_t, p_c):
    hits = sum(exact_p([society(p_t) - society(p_c) for _ in range(BLOCKS)]) <= 0.05 for _ in range(REPLICATES))
    return hits / REPLICATES


def main():
    random.seed(1)
    for p_c in P_C:
        print("p_C", p_c, [round(power(p_t, p_c), 3) for p_t in P_T])


if __name__ == "__main__":
    main()
