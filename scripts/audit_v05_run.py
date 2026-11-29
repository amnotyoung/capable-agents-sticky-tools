"""Audit a completed v0.5 trial without any LLM calls or generated-code execution."""
import argparse
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_champ_mas.provider import canonical, digest, save_json


def read(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def has_answer_key(value):
    if isinstance(value, dict):
        return any(k == 'expected' or has_answer_key(v) for k, v in value.items())
    if isinstance(value, list):
        return any(has_answer_key(v) for v in value)
    return False


def classify_job_rejections(events, prefix):
    """Resolve plan targets against event order, without guessing from error wording."""
    completed = {e['job_id']: e['round'] for e in prefix['events']
                 if e['kind'] == 'service_result' and e['correct']}
    jobs = set(prefix['jobs'])
    known = {a: set(value['known_jobs']) for a, value in prefix['agents'].items()}
    plan, index, last_job = [], 0, None
    counts = Counter()
    for event in events:
        kind, actor = event['kind'], event['actor']
        if kind == 'service_request_arrived':
            jobs.add(event['job_id'])
        elif kind == 'service_result' and event['correct']:
            completed[event['job_id']] = event['round']
        elif kind == 'plan':
            plan, index, last_job = event['proposal']['plan'], 0, None
        elif kind == 'evidence_inspected':
            last_job = event['job_id']
            known[actor].add(last_job)
        elif kind == 'action_result':
            step = plan[index]
            index += 1
            assert step['operation'] == event['operation']
            if event.get('reason') != 'inspect an open job first':
                continue
            target = last_job if step['target'] == '$last_job' else step['target']
            if target in completed:
                cause = ('completed_earlier_same_period' if completed[target] == event['round']
                         else 'completed_in_prior_period')
            elif target not in jobs:
                cause = 'unknown_job_identifier'
            elif target not in known[actor]:
                cause = 'job_not_inspected_by_actor'
            else:
                raise AssertionError('Unexplained job rejection')
            counts[cause] += 1
    return dict(counts)


def audit(source):
    source = Path(source)
    manifest = read(source / 'manifest.json')
    assert manifest['status'] == 'completed'
    config = manifest['config']
    assert config['environment'] == 'autonomous_v05'
    successes = [r for r in rows(source / 'calls.jsonl') if 'parsed' in r]
    identities = [canonical(r['metadata']) for r in successes]
    assert len(identities) == len(set(identities)), 'Repeated completed decisions'
    decision_rows = [r for r in successes if r['metadata']['kind'] == 'decision']
    agents = read(source / 'branch_point.json')['agents']
    expected = {(arm, period, actor)
                for arm, periods in [('shared', range(config['pre_rounds'])),
                                     ('N', range(config['pre_rounds'], config['pre_rounds'] + config['post_rounds'])),
                                     ('I', range(config['pre_rounds'], config['pre_rounds'] + config['post_rounds']))]
                for period in periods for actor in agents}
    actual = {(r['metadata']['arm'], r['metadata']['round'], r['metadata']['actor']) for r in decision_rows}
    assert actual == expected and len(decision_rows) == len(expected)
    assert all(not has_answer_key(json.loads(r['request']['input'][1]['content'])) for r in successes)
    assert len(set(manifest['arm_prefix_hashes'].values())) == 1
    assert manifest['branch_point_hash'] == digest(read(source / 'branch_point.json'))
    assert all(digest(read(source / arm / 'checkpoint.json')) == manifest['final_state_hashes'][arm] for arm in ['N', 'I'])

    # A resumed run is one trial. Recover the failed transport attempts as well.
    attempts, lineage = {}, []
    folder = source
    while True:
        item = read(folder / 'manifest.json')
        lineage.append({'directory': folder.name, 'status': item['status'],
                        'cumulative_attempts': item['calls'], 'commit': item['provenance']['commit'],
                        'started_at': item['started_at'], 'ended_at': item['ended_at'],
                        'source_hashes': item['provenance']['source_hashes']})
        for path in [folder / 'calls.jsonl', *sorted((folder / 'network_attempts').glob('attempt-*.jsonl'))]:
            for record in rows(path):
                number = record['call']
                if number in attempts:
                    assert attempts[number]['request_hash'] == record['request_hash']
                if number not in attempts or record.get('record_type') == 'result':
                    attempts[number] = record
        previous = item.get('resume', {}).get('source')
        if not previous:
            break
        candidate = Path(previous)
        folder = candidate if candidate.exists() else source.parent / candidate.name
    assert sorted(attempts) == list(range(1, manifest['calls'] + 1))
    assert len(attempts) <= config['max_calls']
    behavior_files = ['ai_champ_mas/autonomy_data.py',
                      'ai_champ_mas/autonomy_schema.py', 'ai_champ_mas/autonomy_analysis.py',
                      'ai_champ_mas/code_worker.py', 'ai_champ_mas/sandbox.py',
                      'prompts/runtime_autonomy_v05.txt']
    assert all(len({x['source_hashes'][file] for x in lineage}) == 1 for file in behavior_files)
    # Reviewed diff d1a444b..57554ca: only the frozen request collection in step()
    # switches to complete_many; observations, action order and application stay equal.
    reviewed_dispatch_hashes = {
        'b90bb6d0e6849e89e77789812a00afd10d64d846541b8fb745b6e8a4b3a19f3c',
        '61b29b4f850f3161a2877a379b57790bbf93c74244d19d2fd145db51d2349667'}
    assert {x['source_hashes']['ai_champ_mas/autonomy.py'] for x in lineage} <= reviewed_dispatch_hashes
    returned = [r for r in attempts.values() if r.get('usage')]
    usage = {field: sum(r['usage'].get(field, 0) for r in returned)
             for field in ['input_tokens', 'output_tokens']}
    cached = sum(r['usage'].get('input_tokens_details', {}).get('cached_tokens', 0) for r in returned)
    writes = sum(r['usage'].get('input_tokens_details', {}).get('cache_write_tokens', 0) for r in returned)
    assert usage == manifest['usage']
    pricing = manifest['preflight']['pricing_reference']
    usd = ((usage['input_tokens'] - cached - writes) * pricing['usd_per_million_input']
           + cached * pricing['usd_per_million_cached_input'] + writes * pricing['usd_per_million_cache_write']
           + usage['output_tokens'] * pricing['usd_per_million_output']) / 1e6

    arms = {}
    for arm in ['N', 'I']:
        events = rows(source / arm / 'events.jsonl')
        state = read(source / arm / 'checkpoint.json')
        summary = read(source / arm / 'summary.json')
        services = [e for e in events if e['kind'] == 'service_result']
        assert sum(e['correct'] for e in services) == summary['completed_service_requests']
        failures = Counter(e['reason'] for e in events if e['kind'] == 'action_result' and not e['accepted'])
        uses = [e for e in services if e['correct'] and e['method'] == 'run_artifact'
                and any(c != e['actor'] for c in e['contributors'])]
        assay = read(source / arm / 'portfolio_assay.json')
        families = {}
        for artifact in assay['artifacts']:
            for case in artifact['tests']:
                group = families.setdefault(case['family'], {'passed': 0, 'cases': 0})
                group['cases'] += 1
                group['passed'] += bool(case['passed'])
        arms[arm] = {'summary': summary, 'rejection_reasons': dict(failures),
                     'job_rejection_diagnosis': classify_job_rejections(events, read(source / 'branch_point.json')),
                     'verified_reuse_events': uses,
                     'project_descriptions': list(state['projects'].values()),
                     'accepted_operations': dict(Counter(e['operation'] for e in events if e['kind'] == 'action_result' and e['accepted'])),
                     'assay': {'python_artifacts': len(assay['artifacts']),
                               'passing_at_least_one_case': assay['artifacts_passing_at_least_one_case'],
                               'by_family': families,
                               'note': assay['note']}}
    return {'as_of': '2026-10-10', 'status': 'completed_single_engineering_pair',
            'source_directory': str(source), 'model': config['model'], 'reasoning_effort': config['reasoning_effort'],
            'config': config, 'decision_slots_completed': len(decision_rows),
            'successful_model_responses': len(successes),
            'response_purposes': dict(Counter(r['metadata']['kind'] for r in successes)),
            'api_attempts_including_transport_failures': len(attempts),
            'attempt_statuses': dict(Counter(r['status'] for r in attempts.values())),
            'returned_usage': {**usage, 'cached_input_tokens': cached, 'cache_write_tokens': writes},
            'cost': {'estimate_usd_for_returned_usage': round(usd, 6), 'pricing': pricing,
                     'unknown_usage_attempts': sum(not r.get('usage') for r in attempts.values()),
                     'note': 'Not an invoice or total-cost guarantee; requests without returned usage may be billable.'},
            'checks': {'complete_decision_grid': True, 'no_expected_answer_keys_in_observations': True,
                       'same_prefix_hash': True, 'final_checkpoint_hashes_match': True,
                       'attempt_cap_respected': True, 'nontransport_contract_source_hashes_identical': True,
                       'world_dispatch_change_reviewed': 'Only frozen request collection uses complete_many; semantic application order is preserved. Source hashes differ and are retained.'},
            'lineage_newest_first': lineage, 'arms': arms,
            'comparison': read(source / 'comparison.json'),
            'interpretation': 'One society pair with shared pre-periods. No significance, population inference or real-policy causal effect is estimated.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--replay', type=Path)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    result = audit(args.source)
    if args.replay:
        replay = read(args.replay / 'manifest.json')
        original = read(args.source / 'manifest.json')
        assert replay['status'] == 'completed' and not replay['live_llm']
        assert replay['final_state_hashes'] == original['final_state_hashes']
        result['replay'] = {'directory': str(args.replay), 'final_state_hashes_match': True,
                            'model_api_calls': 0, 'recorded_responses_consumed': replay['calls']}
    if args.archive:
        result['archive'] = {'path': str(args.archive), 'bytes': args.archive.stat().st_size,
                             'sha256': hashlib.sha256(args.archive.read_bytes()).hexdigest()}
    save_json(args.output, result)
    print(json.dumps({'output': str(args.output), 'status': result['status'],
                      'decision_slots': result['decision_slots_completed'],
                      'attempts': result['api_attempts_including_transport_failures']}, indent=2))
