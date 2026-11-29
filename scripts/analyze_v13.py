"""Prespecified v0.13 analysis. Read-only; no model/API call.

Unit: block (one seed). Only blocks whose three conditions all completed are
analysed; others are listed and excluded, never imputed.

Primary outcome per condition: designated recipients (0-3) with at least one
reuse event in post periods 4-28 (the injection period through the end).
Reuse is the v0.12 funnel rule: a correct run_artifact service_result with a
contributor other than the actor; any other-author tool counts.

Primary test: block-paired T-C, exact sign-flip permutation, two-sided 0.05.
Secondary: T-M and M-C, same test, Holm-adjusted over the two.
Non-rejection is reported as inconclusive, not as no effect.

    python3 scripts/analyze_v13.py --output research/v13_results.json
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ('C', 'M', 'T')
SEEDS = range(4201, 4225)
WINDOW = (4, 28)


def read_lines(path, tries=30):
    for _ in range(tries):
        try:
            return Path(path).read_text().splitlines()
        except (OSError, TimeoutError) as error:
            print('retry', path, error, file=sys.stderr, flush=True)
            time.sleep(20)
    raise SystemExit('cannot read ' + str(path))


def arm_metrics(events, designated):
    injection = next(e for e in events if e['kind'] == 'v13_injection')
    post_start = injection['round'] - injection['post_period'] + 1
    injected_messages = set(injection['message_events'])
    owner, kind = {}, {}
    out = {'designated_reusers': [], 'designated_reuse_events': 0, 'other_reusers': [], 'first_reuse_post_period': {},
           'designated_sandbox_requested': set(), 'designated_prepared_other_python': set(),
           'designated_reference_received': set(), 'endogenous_deliveries_to_designated': 0,
           'correct_service_results': 0, 'last_post_period': 0}
    for e in events:
        k, a = e['kind'], e.get('actor')
        p = e['round'] - post_start + 1
        out['last_post_period'] = max(out['last_post_period'], p)
        if k == 'artifact_created':
            owner[e['artifact_id']] = a
            kind[e['artifact_id']] = e.get('kind_of_artifact')
        if k == 'service_result' and e.get('correct'):
            out['correct_service_results'] += 1
        in_window = WINDOW[0] <= p <= WINDOW[1]
        if not in_window:
            continue
        if k == 'service_result' and e.get('method') == 'run_artifact' and e.get('correct') \
                and any(c != a for c in e.get('contributors', [])):
            if a in designated:
                out['designated_reuse_events'] += 1
                out['first_reuse_post_period'].setdefault(a, p)
            elif a not in out['other_reusers']:
                out['other_reusers'].append(a)
        if a not in designated:
            continue
        if k == 'sandbox_requested':
            out['designated_sandbox_requested'].add(a)
        elif k == 'artifact_prepared' and kind.get(e['artifact_id']) == 'python' and owner.get(e['artifact_id']) != a:
            out['designated_prepared_other_python'].add(a)
        elif k == 'reference_received':
            out['designated_reference_received'].add(a)
        elif k == 'message_received' and e.get('source_event') not in injected_messages \
                and any(kind.get(x) == 'python' and owner.get(x) != a for x in e.get('artifact_ids', [])):
            out['endogenous_deliveries_to_designated'] += 1
    out['designated_reusers'] = sorted(out['first_reuse_post_period'])
    out['Y'] = len(out['designated_reusers'])
    for key in ['designated_sandbox_requested', 'designated_prepared_other_python', 'designated_reference_received']:
        out[key] = len(out[key])
    out['other_reusers'] = len(out['other_reusers'])
    return out


def sign_flip_p(diffs):
    """Exact two-sided p for the sum of block differences under random signs."""
    nonzero = [d for d in diffs if d]
    observed = abs(sum(diffs))
    dist = Counter({0: 1})
    for d in nonzero:
        nxt = Counter()
        for s, n in dist.items():
            nxt[s + d] += n
            nxt[s - d] += n
        dist = nxt
    total = 2 ** len(nonzero)
    return sum(n for s, n in dist.items() if abs(s) >= observed) / total


def contrast(blocks, a, b):
    diffs = [blk[a]['Y'] - blk[b]['Y'] for blk in blocks]
    return {'contrast': f'{a}-{b}', 'blocks': len(diffs), 'mean_difference': sum(diffs) / len(diffs) if diffs else None,
            'positive': sum(d > 0 for d in diffs), 'negative': sum(d < 0 for d in diffs),
            'zero': sum(d == 0 for d in diffs), 'p_two_sided': sign_flip_p(diffs) if diffs else None, 'differences': diffs}


def holm(rows, alpha=0.05):
    order = sorted(range(len(rows)), key=lambda i: rows[i]['p_two_sided'])
    reject_continue = True
    for rank, i in enumerate(order):
        threshold = alpha / (len(rows) - rank)
        rows[i]['holm_threshold'] = threshold
        rows[i]['holm_reject'] = reject_continue and rows[i]['p_two_sided'] <= threshold
        reject_continue = rows[i]['holm_reject']
    return rows


def load_block(seed, root=ROOT):
    folder = root / f'runs/autonomy-v13-seed{seed}'
    if not (folder / 'manifest.json').exists():
        return None, 'not_run'
    manifest = json.loads('\n'.join(read_lines(folder / 'manifest.json')))
    if manifest.get('status') != 'completed':
        return None, manifest.get('status', 'unknown')
    designated = manifest['designated_recipients']
    arms = {}
    for c in CONDITIONS:
        events = [json.loads(line) for line in read_lines(folder / c / 'events.jsonl')]
        arms[c] = arm_metrics(events, designated)
        if arms[c]['last_post_period'] < WINDOW[1]:
            return None, 'short_arm'
    return {'seed': seed, 'designated': designated, **arms}, 'completed'


def analyse(root=ROOT, seeds=SEEDS):
    blocks, excluded = [], []
    for seed in seeds:
        block, status = load_block(seed, root)
        if block is None:
            excluded.append({'seed': seed, 'status': status})
        else:
            blocks.append(block)
    result = {'kind': 'v13_prespecified_analysis', 'new_model_api_calls': 0, 'blocks_analysed': len(blocks),
              'excluded': excluded, 'window_post_periods': list(WINDOW)}
    if not blocks:
        return result
    primary = contrast(blocks, 'T', 'C')
    primary['reject_at_0.05'] = primary['p_two_sided'] <= 0.05
    primary['reading'] = 'difference detected' if primary['reject_at_0.05'] else 'inconclusive (not evidence of no effect)'
    result['primary'] = primary
    result['secondary'] = holm([contrast(blocks, 'T', 'M'), contrast(blocks, 'M', 'C')])
    fields = ['Y', 'designated_reuse_events', 'other_reusers', 'designated_sandbox_requested',
              'designated_prepared_other_python', 'designated_reference_received',
              'endogenous_deliveries_to_designated', 'correct_service_results']
    result['descriptive_by_condition'] = {c: {f: sum(b[c][f] for b in blocks) for f in fields} for c in CONDITIONS}
    result['first_reuse_post_periods'] = {c: sorted(p for b in blocks for p in b[c]['first_reuse_post_period'].values())
                                          for c in CONDITIONS}
    result['blocks'] = blocks
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(analyse(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
