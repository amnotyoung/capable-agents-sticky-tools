"""Read-only reuse-funnel extraction for every saved v0.12 society.

No model/API call and no change to saved runs. Includes interrupted pairs,
which are right-censored at their last recorded round (resume directories are
used where present). "Reuse" here is a correct ``run_artifact`` service result
with a contributor other than the actor; workflow reuse is not counted, so
totals can be below ``verified_reuse_events`` in the audited summaries.
Interrupted pairs have not passed the frozen audit or replay.

    python3 scripts/analyze_v12_reuse_funnel.py \
        --output research/v12_reuse_funnel_2026-11-11.json
"""
import argparse, json, os, statistics, sys, time
from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[1]) + '/'
parser = argparse.ArgumentParser()
parser.add_argument('--output', required=True)
OUT = parser.parse_args().output


def read_lines(f):
    for attempt in range(30):
        try:
            with open(f) as h:
                return h.readlines()
        except OSError as err:
            print('retry', f, err, file=sys.stderr, flush=True)
            time.sleep(20)
    raise SystemExit('cannot read ' + f)


rows = []
for v in 'ABCDE':
    for s in range(4101, 4109):
        d = f'{ROOT}runs/autonomy-v12-{v}-seed{s}'
        if os.path.isdir(d + '-resume1'):
            d += '-resume1'
        for arm in 'NI':
            f = f'{d}/{arm}/events.jsonl'
            if not os.path.exists(f):
                continue
            author, kind, last = {}, {}, 0
            st = dict(make=None, test=None, offer=None, sandbox=None, prep=None, reuse=None, selfuse=None)
            cnt = dict(py_mentor=0, py_focal=0, reuse=0, selfuse=0)
            offered, sand, prepd, reusers = {}, {}, {}, {}
            reuse_rounds = []

            def first(k, r):
                if st[k] is None:
                    st[k] = r

            for l in read_lines(f):
                e = json.loads(l)
                k = e['kind']
                r = e.get('round') or 0
                last = max(last, r)
                a = e.get('actor') or ''
                if k == 'artifact_created':
                    author[e['artifact_id']] = a
                    kind[e['artifact_id']] = e.get('kind_of_artifact')
                    if e.get('kind_of_artifact') == 'python':
                        first('make', r)
                        cnt['py_mentor' if a.startswith('mentor') else 'py_focal'] += 1
                elif k == 'artifact_tested' and kind.get(e['artifact_id']) == 'python' and any(x.get('passed') for x in e.get('results', [])):
                    first('test', r)
                elif k == 'artifact_published' and kind.get(e['artifact_id']) == 'python':
                    first('offer', r)
                elif k == 'message_received' and not a.startswith('mentor') and any(kind.get(i) == 'python' and author.get(i) != a for i in e.get('artifact_ids', [])):
                    first('offer', r)
                    offered.setdefault(a, r)
                elif k == 'sandbox_requested' and not a.startswith('mentor'):
                    first('sandbox', r)
                    sand.setdefault(a, r)
                elif k == 'artifact_prepared' and kind.get(e['artifact_id']) == 'python' and author.get(e['artifact_id']) != a:
                    first('prep', r)
                    prepd.setdefault(a, r)
                elif k == 'service_result' and e.get('method') == 'run_artifact' and e.get('correct'):
                    if any(c != a for c in e.get('contributors', [])):
                        first('reuse', r)
                        reusers.setdefault(a, r)
                        cnt['reuse'] += 1
                        reuse_rounds.append(r)
                    else:
                        first('selfuse', r)
                        cnt['selfuse'] += 1
            rows.append(dict(variant=v, seed=s, arm=arm, resumed=d.endswith('resume1'), last_round=last,
                             first=st, counts=cnt, offered=offered, sandbox=sand, prepared=prepd,
                             reusers=reusers, reuse_rounds=reuse_rounds))

def post(r):
    return None if r is None else r - 1  # round 2 is post period 1


recipients = [(r, a, t) for r in rows for a, t in r['offered'].items()]
followed = [x for x in recipients if x[0]['last_round'] - x[2] >= 5]
lags = sorted(r['reusers'][a] - t for r, a, t in recipients if a in r['reusers'])
events = [post(x) for r in rows for x in r['reuse_rounds']]
reached24 = [r for r in rows if post(r['last_round']) >= 24]


def arm_block(rs):
    return {
        'societies': len(rs),
        'with_mentor_python': sum(1 for r in rs if r['counts']['py_mentor']),
        'with_direct_delivery': sum(1 for r in rs if r['offered']),
        'with_reuse': sum(1 for r in rs if r['counts']['reuse']),
        'with_self_made_tool_use': sum(1 for r in rs if r['counts']['selfuse']),
        'reuse_events': sum(r['counts']['reuse'] for r in rs),
        'recipients': sum(len(r['offered']) for r in rs),
        'reusers': sum(len(r['reusers']) for r in rs),
    }


pairs = {}
for r in rows:
    pairs.setdefault((r['variant'], r['seed']), {})[r['arm']] = r['counts']['reuse']
delivered = [r for r in rows if r['offered']]
result = {
    'as_of': '2026-11-11',
    'scope': 'Read-only extraction from saved v0.12 events. No model/API call. '
             'Interrupted pairs are unaudited and right-censored.',
    'definitions': {
        'direct_delivery': 'message_received by an internal actor carrying another author\'s Python artifact',
        'reuse': 'correct run_artifact service_result with a contributor other than the actor',
        'post_period': 'round - 1',
    },
    'aggregate': {
        'all': arm_block(rows),
        'N': arm_block([r for r in rows if r['arm'] == 'N']),
        'I': arm_block([r for r in rows if r['arm'] == 'I']),
        'by_variant': {v: arm_block([r for r in rows if r['variant'] == v]) for v in 'ABCDE'},
        'reuse_given_direct_delivery': [sum(1 for r in delivered if r['counts']['reuse']), len(delivered)],
        'reuse_without_direct_delivery': [sum(1 for r in rows if not r['offered'] and r['counts']['reuse']),
                                          sum(1 for r in rows if not r['offered'])],
        'first_delivery_post_periods': sorted(post(min(r['offered'].values())) for r in delivered),
        'recipients_prepared': sum(1 for r, a, t in recipients if a in r['prepared']),
        'recipients_reused': len(lags),
        'recipients_with_5_periods_followup': {
            arm: [sum(1 for r, a, t in followed if r['arm'] == arm and a in r['reusers']),
                  sum(1 for r, a, t in followed if r['arm'] == arm)] for arm in 'NI'},
        'delivery_to_first_reuse_lags': lags,
        'delivery_to_first_reuse_median': statistics.median(lags) if lags else None,
        'reuse_events_after_period_24': [sum(1 for x in events if x > 24), len(events)],
        'societies_reaching_24': len(reached24),
        'of_those_reuse_by_24': sum(1 for r in reached24 if any(post(x) <= 24 for x in r['reuse_rounds'])),
        'of_those_reuse_ever': sum(1 for r in reached24 if r['counts']['reuse']),
        'pairs_I_more': sum(1 for p in pairs.values() if p.get('I', 0) > p.get('N', 0)),
        'pairs_N_more': sum(1 for p in pairs.values() if p.get('N', 0) > p.get('I', 0)),
        'pairs_equal_nonzero': sum(1 for p in pairs.values() if p.get('N', 0) == p.get('I', 0) > 0),
        'pairs_both_zero': sum(1 for p in pairs.values() if p.get('N', 0) == p.get('I', 0) == 0),
    },
    'societies': rows,
}
Path(OUT).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(result['aggregate'], ensure_ascii=False, indent=1))
