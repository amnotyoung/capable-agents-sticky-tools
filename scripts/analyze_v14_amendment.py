"""Prespecified amendment to the v0.14 analysis: competing-hypothesis tests. Read-only.

Added on 2026-11-12, after the freeze and before any smoke or matrix result
was read, because the frozen primary test (Page's L, one-sided increasing)
cannot register the capability-trap prediction (Repenning & Sterman 2001,
doi:10.2307/41166101: pressure crowds out improvement investment) or the
slack inverted-U (Nohria & Gulati 1996, doi:10.2307/256998).

The frozen primary and secondary tests are unchanged and reported first.
Amendment family (Holm over these three, alpha 0.05):
  A1  decreasing trend L0 > L1 > L2: Page's L on reversed order, exact, one-sided
  A2  inverted U: per-block contrast 2*L1 - L0 - L2, exact sign-flip, two-sided;
      read as inverted U only if rejected and the mean contrast is positive
  A3  L2 - L1: exact sign-flip, two-sided
Same outcome, inclusion and blocks as the frozen analysis.

    python3 scripts/analyze_v14_amendment.py --output research/v14_results_amendment.json
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v14 import analyse, page_test, contrast
from analyze_v13 import sign_flip_p


def reversed_blocks(blocks):
    return [{'L0': b['L2'], 'L1': b['L1'], 'L2': b['L0']} for b in blocks]


def holm_p(rows, alpha=0.05):
    order = sorted(range(len(rows)), key=lambda i: rows[i]['p'])
    keep = True
    for rank, i in enumerate(order):
        threshold = alpha / (len(rows) - rank)
        rows[i]['holm_threshold'] = threshold
        rows[i]['holm_reject'] = keep and rows[i]['p'] <= threshold
        keep = rows[i]['holm_reject']
    return rows


def amendment_tests(blocks):
    a1 = page_test(reversed_blocks(blocks))
    quad = [2 * b['L1']['Y'] - b['L0']['Y'] - b['L2']['Y'] for b in blocks]
    a3 = contrast(blocks, 'L2', 'L1')
    rows = holm_p([
        {'id': 'A1', 'test': 'decreasing trend L0 > L1 > L2 (Page, one-sided)', 'p': a1['p_one_sided'], 'detail': a1},
        {'id': 'A2', 'test': 'inverted U, contrast 2*L1 - L0 - L2 (sign-flip, two-sided)', 'p': sign_flip_p(quad),
         'detail': {'mean_contrast': sum(quad) / len(quad), 'contrasts': quad}},
        {'id': 'A3', 'test': 'L2 - L1 (sign-flip, two-sided)', 'p': a3['p_two_sided'], 'detail': a3},
    ])
    a2 = rows[1]
    a2['reading'] = ('inverted U' if a2['holm_reject'] and a2['detail']['mean_contrast'] > 0 else
                     'U-shaped' if a2['holm_reject'] else 'inconclusive')
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    frozen = analyse()
    result = {'kind': 'v14_analysis_with_amendment', 'frozen_analysis': frozen,
              'amendment_record': 'research/v14_analysis_amendment_2026-11-12.json'}
    if frozen.get('blocks'):
        result['amendment_tests'] = amendment_tests(frozen['blocks'])
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
