"""Prespecified v0.14 analysis. Read-only; no model/API call.

Unit: block (one seed). Only blocks whose three levels all completed 48 post
periods are analysed; others are listed and excluded, never imputed.

Primary outcome per level: internal staff (0-12) with at least one reuse event
in post periods 1-48. Reuse is the v0.12 funnel rule: a correct run_artifact
service_result with a contributor other than the actor.

Primary test: Page's L trend test for L0 < L1 < L2 within blocks, exact
permutation distribution with midranks for ties, one-sided 0.05.
Secondary: L1-L0 and L2-L0, exact sign-flip, two-sided, Holm over the two.
Non-rejection is reported as inconclusive, not as no effect.

    python3 scripts/analyze_v14.py --output research/v14_results.json
"""
import argparse
from collections import Counter
from itertools import permutations
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v13 import sign_flip_p, holm  # same exact tests, frozen with v0.13

LEVELS = ('L0', 'L1', 'L2')
POST = 48


def read_lines(path, tries=30):
    for _ in range(tries):
        try:
            return Path(path).read_text().splitlines()
        except (OSError, TimeoutError) as error:
            print('retry', path, error, file=sys.stderr, flush=True)
            time.sleep(20)
    raise SystemExit('cannot read ' + str(path))


def level_metrics(events, post_start, focal):
    owner, kind = {}, {}
    m = {'reusers': {}, 'reuse_events': 0, 'self_use_events': 0, 'focal_python_created': 0,
         'direct_deliveries': 0, 'correct_results': 0, 'last_post_period': 0, 'reusers_by_24': set()}
    for e in events:
        k, a = e['kind'], e.get('actor')
        p = e['round'] - post_start + 1
        m['last_post_period'] = max(m['last_post_period'], p)
        if k == 'artifact_created':
            owner[e['artifact_id']] = a
            kind[e['artifact_id']] = e.get('kind_of_artifact')
            if e.get('kind_of_artifact') == 'python' and a in focal and p >= 1:
                m['focal_python_created'] += 1
        if p < 1 or p > POST:
            continue
        if k == 'service_result' and e.get('correct'):
            m['correct_results'] += 1
            if e.get('method') == 'run_artifact' and a in focal:
                if any(c != a for c in e.get('contributors', [])):
                    m['reuse_events'] += 1
                    m['reusers'].setdefault(a, p)
                    if p <= 24:
                        m['reusers_by_24'].add(a)
                else:
                    m['self_use_events'] += 1
        if k == 'message_received' and a in focal and any(
                kind.get(x) == 'python' and owner.get(x) not in (None, a) for x in e.get('artifact_ids', [])):
            m['direct_deliveries'] += 1
    m['Y'] = len(m['reusers'])
    m['Y24'] = len(m.pop('reusers_by_24'))
    m['first_reuse_post_periods'] = sorted(m.pop('reusers').values())
    return m


def midranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def page_test(blocks):
    """Exact one-sided Page L for increasing outcome across LEVELS order."""
    weights = range(1, len(LEVELS) + 1)
    observed, dist = 0, Counter({0: 1})
    for b in blocks:
        ranks = midranks([b[lv]['Y'] for lv in LEVELS])
        observed += round(2 * sum(w * r for w, r in zip(weights, ranks)))
        options = Counter(round(2 * sum(w * r for w, r in zip(weights, perm))) for perm in permutations(ranks))
        nxt = Counter()
        for s, n in dist.items():
            for v, m in options.items():
                nxt[s + v] += n * m
        dist = nxt
    total = sum(dist.values())
    p = sum(n for s, n in dist.items() if s >= observed) / total
    return {'L_times_2': observed, 'p_one_sided': p, 'blocks': len(blocks)}


def contrast(blocks, a, b):
    diffs = [blk[a]['Y'] - blk[b]['Y'] for blk in blocks]
    return {'contrast': f'{a}-{b}', 'blocks': len(diffs), 'mean_difference': sum(diffs) / len(diffs),
            'positive': sum(d > 0 for d in diffs), 'negative': sum(d < 0 for d in diffs),
            'zero': sum(d == 0 for d in diffs), 'p_two_sided': sign_flip_p(diffs), 'differences': diffs}


def load_block(seed, root=ROOT):
    folder = root / f'runs/autonomy-v14-seed{seed}'
    if not (folder / 'manifest.json').exists():
        return None, 'not_run'
    manifest = json.loads('\n'.join(read_lines(folder / 'manifest.json')))
    if manifest.get('status') != 'completed':
        return None, manifest.get('status', 'unknown')
    branch = json.loads('\n'.join(read_lines(folder / 'branch_point.json')))
    post_start = branch['round'] + 1
    focal = set(branch['focal_agents'])
    block = {'seed': seed}
    for lv in LEVELS:
        events = [json.loads(line) for line in read_lines(folder / lv / 'events.jsonl')]
        block[lv] = level_metrics(events, post_start, focal)
        checkpoint = json.loads('\n'.join(read_lines(folder / lv / 'checkpoint.json')))
        block[lv]['open_jobs_end'] = sum(j['status'] == 'open' for j in checkpoint['jobs'].values())
        if block[lv]['last_post_period'] < POST:
            return None, 'short_level'
    return block, 'completed'


def analyse(root=ROOT, seeds=None):
    if seeds is None:
        sys.path.insert(0, str(ROOT))
        from ai_champ_mas_v14.runner import MATRIX_SEEDS
        seeds = MATRIX_SEEDS
    blocks, excluded = [], []
    for seed in seeds:
        block, status = load_block(seed, root)
        (blocks.append(block) if block else excluded.append({'seed': seed, 'status': status}))
    result = {'kind': 'v14_prespecified_analysis', 'new_model_api_calls': 0, 'blocks_analysed': len(blocks),
              'excluded': excluded, 'window_post_periods': [1, POST]}
    if not blocks:
        return result
    primary = page_test(blocks)
    primary['reject_at_0.05'] = primary['p_one_sided'] <= 0.05
    primary['reading'] = 'increasing trend detected' if primary['reject_at_0.05'] else 'inconclusive (not evidence of no trend)'
    result['primary'] = primary
    result['secondary'] = holm([contrast(blocks, 'L1', 'L0'), contrast(blocks, 'L2', 'L0')])
    fields = ['Y', 'Y24', 'reuse_events', 'self_use_events', 'focal_python_created', 'direct_deliveries',
              'correct_results', 'open_jobs_end']
    result['descriptive_by_level'] = {lv: {f: sum(b[lv][f] for b in blocks) for f in fields} for lv in LEVELS}
    result['first_reuse_post_periods'] = {lv: sorted(p for b in blocks for p in b[lv]['first_reuse_post_periods'])
                                          for lv in LEVELS}
    result['blocks'] = blocks
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(analyse(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
