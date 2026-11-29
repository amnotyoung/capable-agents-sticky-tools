"""Read-only trace accounting for v0.8 throughput; no API calls or agent execution.

Outcome decompositions are accounting identities, not component causal effects.
Independent answer checks decode the saved inputs without using the generator.
"""
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'research/v08_throughput_diagnosis_2026-10-12.json'


def read(path):
    return json.loads(path.read_text())


def fingerprint(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def independent_answer(job, dictionary):
    fields = {v: k for k, v in dictionary['fields'].items()}
    codes = {v: k for k, v in dictionary['status_codes'].items()}
    files = {}
    for name, text in job['payload']['files'].items():
        if name.endswith('.jsonl'):
            rows = [json.loads(line) for line in text.splitlines()]
        elif name.endswith('.json'):
            rows = json.loads(text)
        else:
            rows = list(csv.DictReader(io.StringIO(text)))
        files[name] = [{fields[k]: codes.get(str(v), v) if fields[k] == 'status' else v
                        for k, v in row.items()} for row in rows]
    kind = job['kind']
    if kind == 'version_lookup':
        answer = {}
        for q in files['queries.json']:
            matches = [r for r in files['fictional_rules.json'] if r['rule_id'] == q['rule_id']
                       and r['from'] <= q['date'] < r['to']]
            assert len(matches) <= 1
            answer[q['id']] = str(matches[0]['value']) if matches else 'not_found'
        return answer
    rows = [r for group in files.values() for r in group]
    if kind == 'document_register':
        approved = [r for r in rows if r['status'] == 'approved']
        return {key: f"{r['office']}|{r['amount']}" for key in {r['ref'] for r in approved}
                for r in [max((v for v in approved if v['ref'] == key), key=lambda v: int(v['version']))]}
    latest = [max((r for r in rows if r['transaction'] == key), key=lambda r: int(r['revision']))
              for key in {r['transaction'] for r in rows}]
    return {team: str(sum(int(r['amount']) for r in latest if r['team'] == team and r['status'] == 'confirmed'))
            for team in ['A', 'B', 'C']}


def count_outcomes(events):
    results = [e for e in events if e['kind'] == 'service_result']
    costs = Counter()
    for e in events:
        if e['kind'] == 'effort_spent':
            costs[e['operation']] += e['units']
    return {
        'correct': sum(e['correct'] for e in results),
        'methods': {m: {'attempts': sum(e['method'] == m for e in results) +
                        (sum(e['kind'] == 'code_execution' and not e.get('service_id') and not e['result']['ok'] for e in events) if m == 'run_artifact' else 0),
                        'correct': sum(e['method'] == m and e['correct'] for e in results)}
                    for m in ['submit', 'run_artifact', 'deployed_service']},
        'runtime_failures': sum(e['kind'] == 'code_execution' and not e['result']['ok'] for e in events),
        'effort': dict(sorted(costs.items())),
        'rejections': dict(Counter(e['reason'] for e in events if e['kind'] == 'action_result' and not e['accepted'])),
    }


def diagnose(seed, arm, calls):
    directory = ROOT / f'runs/autonomy-v08-seed{seed}'
    state_path = directory / arm / 'checkpoint.json'
    state = read(state_path)
    events = state['events']
    post = state['post_start']
    end = post + state['config']['post_rounds']
    active_end = post + state['config']['active_rounds']
    observations = {(r['metadata']['round'], r['metadata']['actor'], 0 if r['metadata']['kind'] == 'decision' else 1):
                    json.loads(r['request']['input'][1]['content']) for r in calls
                    if r['metadata']['arm'] in ['shared', arm] and r['metadata']['kind'] in ['decision', 'feedback']}
    for job in state['jobs'].values():
        assert independent_answer(job, state['references'][job['reference_id']]) == job['expected'], job['id']
    post_events = [e for e in events if post <= e['round'] < end]
    record = {'seed': seed, 'arm': arm, 'source_sha256': hashlib.sha256(state_path.read_bytes()).hexdigest(),
              'independently_checked_answers': len(state['jobs']), 'all': count_outcomes(post_events),
              'stages': {name: count_outcomes([e for e in post_events if lo <= e['round'] < hi])
                         for name, lo, hi in [('support', post, active_end), ('after_support', active_end, end)]},
              'organizations': {}, 'actors': {}, 'families': {}, 'manual_attempts': [], 'period_budgets': [],
              'observations': {}, 'python_artifacts': []}
    for org in sorted({a['org'] for a in state['agents'].values()}):
        record['organizations'][org] = count_outcomes([e for e in post_events if e.get('actor') in state['agents']
                                                     and state['agents'][e['actor']]['org'] == org])
    for aid, actor in state['agents'].items():
        record['actors'][aid] = {'nominee': aid in state['nominees'], 'alumnus': aid in state['alumni'],
                                'role': actor['role'], **count_outcomes([e for e in post_events if e.get('actor') == aid])}
    for family in ['document_register', 'version_lookup', 'budget_reconciliation']:
        record['families'][family] = count_outcomes([e for e in post_events if e.get('kind_of_service') == family
                                                   or e['kind'] == 'code_execution' and state['jobs'][e['job_id']]['kind'] == family])
    phases = {}
    previous_wrong = defaultdict(list)
    for event in events:
        aid, period = event.get('actor'), event['round']
        if event['kind'] == 'plan':
            phases[(period, aid)] = event['phase']
        if event['kind'] != 'service_result' or event['method'] != 'submit':
            continue
        job = state['jobs'][event['job_id']]
        obs = observations[(period, aid, phases[(period, aid)])]
        payload = next((j for j in obs['inspected_payloads'] if j['id'] == job['id']), None)
        if payload is not None:
            assert payload['files'] == job['payload']['files']
            assert payload['request'] == job['payload']['request']
            if payload.get('dictionary'):
                assert payload['dictionary'] == state['references'][job['reference_id']]
        output = event['output']
        answers = output.get('answers') if isinstance(output, dict) else None
        normalized = {str(k): str(v) for k, v in answers.items()} if isinstance(answers, dict) else {}
        assert event['correct'] == (isinstance(answers, dict) and set(output) == {'answers'} and normalized == job['expected'])
        differences = {k: {'expected': job['expected'].get(k), 'submitted': normalized.get(k)}
                       for k in sorted(set(normalized) | set(job['expected'])) if normalized.get(k) != job['expected'].get(k)}
        seen = previous_wrong[(job['id'], fingerprint(output))]
        row = {'id': event['id'], 'round': period, 'actor': aid, 'job_id': job['id'],
               'family': job['kind'], 'correct': event['correct'],
               'payload_present': payload is not None,
               'dictionary_present': bool(payload and payload.get('dictionary')),
               'reference_in_known_references': any(r['id'] == job['reference_id'] for r in obs['known_references']),
               'omitted_for_context': obs['omitted_for_context'],
               'output_shape_valid': isinstance(answers, dict) and set(output) == {'answers'},
               'incorrect_answer_entries': len(differences), 'differences': differences,
               'previous_identical_wrong_event_ids': list(seen),
               'matches_other_displayed_job_answer': [j['id'] for j in obs['inspected_payloads']
                                                     if j['id'] != job['id'] and normalized == state['jobs'][j['id']]['expected']]}
        if period >= post:
            record['manual_attempts'].append(row)
        if not event['correct']:
            seen.append(event['id'])
    for period in range(post, end):
        for aid in state['agents']:
            es = [e for e in post_events if e['round'] == period and e.get('actor') == aid]
            obs = observations[(period, aid, 0)]
            effort = Counter()
            for e in es:
                if e['kind'] == 'effort_spent':
                    effort[e['operation']] += e['units']
            duty = sum(v for k, v in effort.items() if k.startswith('scheduled_'))
            opening = obs['resources']['effort']
            remaining = opening - (sum(effort.values()) - duty)
            assert remaining >= 0
            record['period_budgets'].append({'round': period, 'actor': aid, 'duty': duty,
                                           'opening_after_duty': opening, 'incoming_transfer': opening + duty - 4,
                                           'spent': sum(effort.values()), 'transfer_out': effort['allocate'],
                                           'ending_unused': remaining, 'open_jobs_at_decision': obs['open_job_count'],
                                           'has_inspected_payload': bool(obs['inspected_payloads']),
                                           'has_prepared_artifact': bool(obs['prepared_artifact_ids']),
                                           'correct': sum(e['kind'] == 'service_result' and e['correct'] for e in es)})
    post_obs = [o for (r, a, p), o in observations.items() if r >= post]
    record['observations'] = {'count': len(post_obs),
        'with_context_omissions': sum(bool(o['omitted_for_context']) for o in post_obs),
        'omissions': dict(Counter(k for o in post_obs for k in o['omitted_for_context']))}
    budgets = record['period_budgets']
    record['budget_totals'] = {key: sum(x[key] for x in budgets) for key in ['duty', 'spent', 'incoming_transfer', 'transfer_out', 'ending_unused']}
    base_budget = state['config']['effort_per_round'] * len(state['agents']) * (end - post)
    record['budget_totals']['base_budget'] = base_budget
    assert record['budget_totals']['spent'] + record['budget_totals']['ending_unused'] == base_budget + record['budget_totals']['incoming_transfer']
    record['budget_totals']['discretionary_nontransfer_spending'] = sum(x['spent'] - x['duty'] - x['transfer_out'] for x in budgets)
    record['duty_exposure'] = {'actor_periods': sum(x['duty'] > 0 for x in budgets),
        'below_manual_submission_cost': sum(x['duty'] > 0 and x['opening_after_duty'] < 3 for x in budgets),
        'below_inspect_plus_submit_cost': sum(x['duty'] > 0 and x['opening_after_duty'] < 4 for x in budgets),
        'correct_in_duty_periods': sum(x['correct'] for x in budgets if x['duty'] > 0),
        'unused_in_duty_periods': sum(x['ending_unused'] for x in budgets if x['duty'] > 0)}
    for key, artifact in state['artifacts'].items():
        if artifact['kind'] != 'python':
            continue
        uses = [e for e in post_events if e['kind'] == 'service_result' and e['correct'] and key in e['executed_artifacts']]
        creation = next(e for e in events if e['kind'] == 'artifact_created' and e['artifact_id'] == key)
        record['python_artifacts'].append({'id': key, 'owner': artifact['owner'], 'description': artifact['description'],
                                         'created_round': creation['round'], 'creation_event_id': creation['id'],
                                         'correct_jobs': len(uses), 'families': dict(Counter(e['kind_of_service'] for e in uses)),
                                         'periods': dict(Counter(e['round'] for e in uses)),
                                         'prepared_by': [a for a, profile in state['agents'].items() if key in profile['prepared_artifacts']]})
    summary = read(directory / arm / 'summary.json')
    assert record['all']['correct'] == summary['completed_service_requests']
    assert len(record['manual_attempts']) == record['all']['methods']['submit']['attempts']
    for group in ['actors', 'organizations', 'families', 'stages']:
        assert sum(row['correct'] for row in record[group].values()) == record['all']['correct']
    assert record['all']['methods']['run_artifact']['correct'] == summary['automated_successes']
    assert record['all']['methods']['deployed_service']['correct'] == summary['operational_successes']
    return record


def main():
    frozen = read(ROOT / 'research/v08_frozen_protocol_2026-10-12.json')['provenance_before_commit']['source_hashes']
    for path, expected in frozen.items():
        encoded = json.dumps((ROOT / path).read_text(), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        assert hashlib.sha256(encoded).hexdigest() == expected, path
    result = {'date': '2026-10-12', 'scope': 'Frozen v0.8; all three seeds, no additional API calls.',
              'unchanged_frozen_source_hashes_verified': len(frozen),
              'limits': ['Component effects are not identified by these traces. Budget and outcome decompositions are descriptive.',
                         'Independent answer checks verify synthetic grading only, not realism.',
                         'Unused period effort is not necessarily usable capacity: action costs, information and decision slots are indivisible.',
                         'Repeated wrong outputs can involve different actors; see event identifiers rather than assuming one actor persisted.'],
              'arms': []}
    for seed in [101, 202, 303]:
        with (ROOT / f'runs/autonomy-v08-seed{seed}/calls.jsonl').open() as stream:
            calls = [row for line in stream if 'parsed' in (row := json.loads(line))]
        for arm in ['N', 'I']:
            result['arms'].append(diagnose(seed, arm, calls))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    for r in result['arms']:
        wrong = [x for x in r['manual_attempts'] if not x['correct']]
        print(r['seed'], r['arm'], 'budget', r['budget_totals'], 'duties', r['duty_exposure'])
        print('wrong', len(wrong), 'no payload', sum(not x['payload_present'] for x in wrong),
              'no dictionary', sum(not x['dictionary_present'] for x in wrong),
              'repeated identical', sum(bool(x['previous_identical_wrong_event_ids']) for x in wrong),
              'single wrong entry', sum(x['incorrect_answer_entries'] == 1 for x in wrong), 'context', r['observations'])
        print('actors', {k: v['correct'] for k, v in r['actors'].items()})
    print(OUT)


if __name__ == '__main__':
    main()
