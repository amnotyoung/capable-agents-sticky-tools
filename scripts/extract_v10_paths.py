"""Extract all observed v0.10 assisted-submission, reuse and split-work paths."""
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = {'version': '0.10.0', 'selection': 'All qualifying paths in all completed frozen blocks, not selected by outcome direction.',
              'limits': ['Time ordering and stated reasons do not identify a treatment mechanism.',
                         'A learner can have received a source without using it; source citations are self-report.'],
              'prebranch_artifacts': [], 'ai_assisted_submissions': [], 'split_work': [],
              'reuse': [], 'voluntary_messages': [], 'artifact_portfolios': [], 'artifact_test_contexts': [], 'memory_searches': [], 'reuse_opportunities': [], 'work_attempt_contexts': []}
    batch = json.loads((ROOT/'research/live_autonomy_v10_2026-10-13.json').read_text())
    folders = {b['seed']: Path(b['directory']) for b in batch['blocks']}
    for seed in [101, 202, 303]:
        folder = folders[seed]
        manifest = json.loads((folder/'manifest.json').read_text())
        assert manifest['status'] == 'completed'
        prefix = json.loads((folder/'branch_point.json').read_text())
        output['prebranch_artifacts'].append({'seed': seed, 'artifacts': [
            {k: a[k] for k in ['id', 'owner', 'kind', 'description', 'created']} for a in prefix['artifacts'].values()]})
        calls = [r for line in (folder/'calls.jsonl').read_text().splitlines() if 'parsed' in (r := json.loads(line))]
        observations = {(r['metadata']['arm'], r['metadata']['round'], r['metadata']['actor'], 0 if r['metadata']['kind'] == 'decision' else 1):
                        json.loads(r['request']['input'][1]['content']) for r in calls if r['metadata']['kind'] in ['decision', 'feedback']}
        for arm in ['N', 'I']:
            state = json.loads((folder/arm/'checkpoint.json').read_text())
            events = state['events']; by_id = {e['id']: e for e in events}
            latest_plan = {}; advice_context = {}
            for e in events:
                if e['kind'] == 'plan':
                    latest_plan[e['actor']] = e
                if e['kind'] == 'ai_service_used':
                    p = latest_plan[e['actor']]
                    branch = arm if e['round'] >= 2 else 'shared'
                    obs = observations[(branch, e['round'], e['actor'], p['phase'])]
                    advice_context[e['id']] = {'plan_event': p['id'], 'phase': p['phase'],
                        'effort_at_observation': obs['resources']['effort'],
                        'scheduled_duty_this_period': sum(x['units'] for x in events if x['kind'] == 'effort_spent' and x['actor'] == e['actor'] and x['round'] == e['round'] and x['operation'].startswith('scheduled_')),
                        'public_reason_self_report': p['proposal']['brief_reason']}
                if e['round'] < 2:
                    continue
                if e['kind'] == 'memory_retrieved':
                    output['memory_searches'].append({'seed': seed, 'arm': arm, **e})
                if e['kind'] == 'opportunity_snapshot' and e['phase'] == 0:
                    output['reuse_opportunities'].append({'seed': seed, 'arm': arm, **e})
                if e['kind'] == 'artifact_tested':
                    p = latest_plan[e['actor']]
                    obs = observations[(arm, e['round'], e['actor'], p['phase'])]
                    required = 'ref-'+state['agents'][e['actor']]['org']+'-v'+str(max(0, e['round']//state['config']['reference_change_periods']))
                    output['artifact_test_contexts'].append({'seed': seed, 'arm': arm, 'event': e,
                        'required_current_reference': required,
                        'reference_available_in_test_decision': required in obs['known_reference_ids'],
                        'meaning': 'Reconstructed from actual observation and frozen reference-version rule; not an agent skill score.'})
                if e['kind'] == 'service_result' and e['method'] != 'deployed_service':
                    p = latest_plan[e['actor']]
                    obs = observations[(arm, e['round'], e['actor'], p['phase'])]
                    job = state['jobs'][e['job_id']]
                    output['work_attempt_contexts'].append({'seed': seed, 'arm': arm,
                        'event_id': e['id'], 'period': e['round'], 'actor': e['actor'],
                        'correct': e['correct'], 'method': e['method'], 'family': job['kind'],
                        'reference_required': job['kind'] != 'document_brief',
                        'reference_available_at_decision': job['reference_id'] in obs['known_reference_ids'],
                        'stage': 'support' if e['round']-state['post_start'] < state['config']['active_rounds'] else 'after_support'})
                if e['kind'] == 'service_result' and e['method'] == 'submit_ai':
                    source = by_id[e['ai_source_event']]
                    output['ai_assisted_submissions'].append({'seed': seed, 'arm': arm, 'submission': e,
                        'advice_event': source['id'], 'advice_period': source['round'], 'delay_periods': e['round']-source['round'],
                        'is_nominee': e['actor'] in state['nominees'], 'advice_context': advice_context[source['id']]})
                if e['kind'] == 'work_finished':
                    w = state['work_records'][e['work_id']]
                    output['split_work'].append({'seed': seed, 'arm': arm, 'event': e,
                        'operation': w['operation'], 'target': w['step']['target'], 'invested': w['invested'],
                        'investment_periods': sorted({x['round'] for x in events if x['kind'] == 'work_invested' and x['work_id'] == e['work_id']})})
                if e['kind'] == 'service_result' and e['correct'] and e['method'] in ['run_artifact', 'run_workflow'] and any(a != e['actor'] for a in e['contributors']):
                    output['reuse'].append({'seed': seed, 'arm': arm, 'event': e,
                        'external_author': any(a in state['alumni'] for a in e['contributors']),
                        'is_nominee': e['actor'] in state['nominees']})
                if e['kind'] == 'message_sent' and e['message_kind'] == 'message':
                    output['voluntary_messages'].append({'seed': seed, 'arm': arm, **e,
                        'external_party': e['actor'] in state['alumni'] or e['target'] in state['alumni']})
            for key, a in state['artifacts'].items():
                uses = [e for e in events if e['kind'] == 'service_result' and e['correct'] and key in e['executed_artifacts']]
                output['artifact_portfolios'].append({'seed': seed, 'arm': arm,
                    **{k: a[k] for k in ['id', 'owner', 'kind', 'created', 'description', 'scope']},
                    'correct_uses': len(uses), 'users': dict(Counter(e['actor'] for e in uses))})
    path = ROOT/'research/v10_dynamics_paths_2026-10-13.json'
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2)+'\n')
    print(path)


if __name__ == '__main__':
    main()
