"""Prespecified v0.15 analysis. Read-only; no model/API call.

Unit: block (one seed). Only blocks whose two conditions both completed 48 post
periods are analysed; others are listed and excluded, never imputed.

Outcome per condition: internal staff (0-12) with >=1 reuse in post periods 1-48
(v0.12 rule: correct run_artifact with a contributor other than the actor).

Primary (only confirmatory test): L2A - L2N, i.e. does accountability change
reuse under high pressure; exact sign-flip, two-sided 0.05, so a decrease is
detectable. Everything else is descriptive. Non-rejection is reported as
inconclusive, not as no effect.

    python3 scripts/analyze_v15.py --output research/v15_results.json
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from analyze_v13 import sign_flip_p
from analyze_v14 import level_metrics, read_lines, POST

CONDITIONS = ('L2N', 'L2A')


def accountability_metrics(events, post_start, focal):
    m = Counter()
    for e in events:
        p = e['round'] - post_start + 1
        if p < 1 or p > POST:
            continue
        k = e['kind']
        if k == 'v15_progress_notice':
            m['notices_sent'] += 1
        elif k == 'v15_notice_missed':
            m['notices_missed'] += 1
        elif k == 'performance_interview':
            m['interviews'] += 1
        elif k == 'decision_flow_stopped' and e.get('actor') in focal:
            m['unused_effort'] += e.get('remaining_effort', 0)
        elif k == 'service_result' and e.get('correct'):
            m['correct_on_time' if e.get('on_time') else 'correct_late'] += 1
    return dict(m)


def contrast_from(values):
    return {'blocks': len(values), 'mean': sum(values) / len(values), 'positive': sum(v > 0 for v in values),
            'negative': sum(v < 0 for v in values), 'zero': sum(v == 0 for v in values),
            'p_two_sided': sign_flip_p(values), 'values': values}


def holm(rows, alpha=0.05):
    order = sorted(range(len(rows)), key=lambda i: rows[i]['p_two_sided'])
    keep = True
    for rank, i in enumerate(order):
        threshold = alpha / (len(rows) - rank)
        rows[i]['holm_threshold'] = threshold
        rows[i]['holm_reject'] = keep and rows[i]['p_two_sided'] <= threshold
        keep = rows[i]['holm_reject']
    return rows


def load_block(seed, root=ROOT):
    folder = root / f'runs/autonomy-v15-seed{seed}'
    if not (folder / 'manifest.json').exists():
        return None, 'not_run'
    manifest = json.loads('\n'.join(read_lines(folder / 'manifest.json')))
    if manifest.get('status') != 'completed':
        return None, manifest.get('status', 'unknown')
    branch = json.loads('\n'.join(read_lines(folder / 'branch_point.json')))
    post_start = branch['round'] + 1
    focal = set(branch['focal_agents'])
    block = {'seed': seed}
    for cond in CONDITIONS:
        events = [json.loads(line) for line in read_lines(folder / cond / 'events.jsonl')]
        block[cond] = level_metrics(events, post_start, focal)
        block[cond].update(accountability_metrics(events, post_start, focal))
        checkpoint = json.loads('\n'.join(read_lines(folder / cond / 'checkpoint.json')))
        block[cond]['open_jobs_end'] = sum(j['status'] == 'open' for j in checkpoint['jobs'].values())
        if block[cond]['last_post_period'] < POST:
            return None, 'short_condition'
    return block, 'completed'


def analyse(root=ROOT, seeds=None):
    if seeds is None:
        sys.path.insert(0, str(ROOT))
        from ai_champ_mas_v15.runner import MATRIX_SEEDS
        seeds = MATRIX_SEEDS
    blocks, excluded = [], []
    for seed in seeds:
        block, status = load_block(seed, root)
        (blocks.append(block) if block else excluded.append({'seed': seed, 'status': status}))
    result = {'kind': 'v15_prespecified_analysis', 'new_model_api_calls': 0, 'blocks_analysed': len(blocks),
              'excluded': excluded, 'window_post_periods': [1, POST]}
    if not blocks:
        return result
    y = {c: [b[c]['Y'] for b in blocks] for c in CONDITIONS}
    primary = {'contrast': 'L2A-L2N', **contrast_from([a - n for a, n in zip(y['L2A'], y['L2N'])])}
    primary['reject_at_0.05'] = primary['p_two_sided'] <= 0.05
    primary['reading'] = ('difference detected' if primary['reject_at_0.05']
                          else 'inconclusive (not evidence of no effect)')
    result['primary'] = primary
    result['descriptive_contrasts'] = {
        'Y24 L2A-L2N': contrast_from([b['L2A']['Y24'] - b['L2N']['Y24'] for b in blocks]),
        'reuse_events L2A-L2N': contrast_from([b['L2A']['reuse_events'] - b['L2N']['reuse_events'] for b in blocks]),
        'correct_results L2A-L2N': contrast_from([b['L2A']['correct_results'] - b['L2N']['correct_results'] for b in blocks]),
        'note': 'Descriptive only; p-values are not confirmatory.'}
    fields = ['Y', 'Y24', 'reuse_events', 'self_use_events', 'focal_python_created', 'direct_deliveries',
              'correct_results', 'open_jobs_end', 'notices_sent', 'notices_missed', 'interviews',
              'unused_effort', 'correct_on_time', 'correct_late']
    result['descriptive_by_condition'] = {c: {f: sum(b[c].get(f, 0) for b in blocks) for f in fields} for c in CONDITIONS}
    result['blocks'] = blocks
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(analyse(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
