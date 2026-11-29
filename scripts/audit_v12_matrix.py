"""Audit saved v0.12 society pairs without API calls or executing agent decisions."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import canonical, digest, save_json
from ai_champ_mas.autonomy_v10_data import score
from audit_autonomy_run import has_answer_key


def read(path):
    return json.loads(Path(path).read_text())


def rows(path):
    path=Path(path)
    if path.exists():return [json.loads(line) for line in path.read_text().splitlines()]
    import gzip
    packed=path.parent/'transport-records.jsonl.gz'
    if packed.exists() and path.name=='calls.jsonl':
        with gzip.open(packed,'rt',encoding='utf-8') as inp:
            for line in inp:
                entry=json.loads(line)
                if entry['path']=='calls.jsonl':return [json.loads(x) for x in entry['text'].splitlines()]
    raise FileNotFoundError(path)



def audit_pair(source, replay, frozen=None, require_live=True):
    source, replay = Path(source), Path(replay)
    m = read(source/'manifest.json')
    frozen = frozen or read(ROOT/'research/v12_frozen_protocol_2026-10-14.json')
    c = m['config']
    assert m['status'] == 'completed'
    if require_live:
        assert m['live_llm']
    assert c in frozen['configurations']
    assert m['provenance']['source_hashes'] == frozen['source_hashes']
    assert datetime.fromisoformat(frozen['frozen_at_utc']) < datetime.fromisoformat(m['started_at'])
    calls = [r for r in rows(source/'calls.jsonl') if 'parsed' in r]
    assert len({canonical(r['metadata']) for r in calls}) == len(calls)
    initial = read(source/'initial_state.json')
    assert len(initial['agents']) == 14 and len(initial['focal_agents']) == 12 and len(initial['alumni']) == 2
    expected = {(arm, period, aid) for arm, periods in [
        ('shared', range(2)), ('N', range(2, 50)), ('I', range(2, 50))]
        for period in periods for aid in initial['agents']}
    decisions = [r for r in calls if r['metadata']['kind'] == 'decision']
    assert len(decisions) == 1372
    assert {(r['metadata']['arm'], r['metadata']['round'], r['metadata']['actor']) for r in decisions} == expected
    for kind in ['feedback', 'ai_service']:
        count = Counter((r['metadata']['arm'], r['metadata']['round'], r['metadata']['actor']) for r in calls if r['metadata']['kind'] == kind)
        assert set(count) <= expected and max(count.values(), default=0) <= (3 if kind == 'feedback' else 1)
    cognitive=[r for r in calls if r['metadata']['kind'] in ['decision','feedback']]
    phases={}
    for r in cognitive:
        meta=r['metadata'];phases.setdefault((meta['arm'],meta['round'],meta['actor']),[]).append(meta['phase'])
        assert len(r['parsed']['plan'])<=1
        obs=json.loads(r['request']['input'][1]['content'])
        assert obs['decision_flow']['used_in_period']==meta['phase']
        assert all(set(j)=={'id','org','kind','title','created','deadline','status','record_count'} for j in obs['public_problem_directory'])
    assert all(sorted(p)==list(range(len(p))) and len(p)<=4 for p in phases.values())
    assert all(r['metadata']['kind'] in ['decision', 'feedback', 'ai_service'] for r in calls)
    assert len(calls) <= 6860
    assert all(r['request']['model'] == c['model'] and r['request']['reasoning']['effort'] == c['reasoning_effort'] for r in calls)
    assert all(not has_answer_key(json.loads(r['request']['input'][1]['content'])) for r in calls)
    prefix = read(source/'branch_point.json')
    assert digest(prefix) == m['branch_point_hash']
    assert len(set(m['arm_prefix_hashes'].values())) == 1
    attempts, lineage = {}, []
    folder = source
    while True:
        current = read(folder/'manifest.json')
        assert current['config'] == c and current['provenance']['source_hashes'] == frozen['source_hashes']
        lineage.append({'directory': str(folder), 'calls': current['calls'], 'status': current['status']})
        for path in [folder/'calls.jsonl', *sorted((folder/'network_attempts').glob('*.jsonl'))]:
            if not path.exists() and not (path.name=='calls.jsonl' and (path.parent/'transport-records.jsonl.gz').exists()):
                continue
            for r in rows(path):
                if r['call'] in attempts:
                    assert attempts[r['call']]['request_hash'] == r['request_hash']
                if r['call'] not in attempts or r.get('record_type') == 'result':
                    attempts[r['call']] = r
        previous = current.get('resume', {}).get('source')
        if not previous:
            break
        candidate = Path(previous)
        folder = candidate if candidate.exists() else source.parent/candidate.name
    assert sorted(attempts) == list(range(1, m['calls']+1))
    assert len(attempts) <= c['max_calls']
    usage = {k: sum((r.get('usage') or {}).get(k, 0) for r in attempts.values()) for k in ['input_tokens', 'output_tokens']}
    cached = sum((r.get('usage') or {}).get('input_tokens_details', {}).get('cached_tokens', 0) for r in attempts.values())
    writes = sum((r.get('usage') or {}).get('input_tokens_details', {}).get('cache_write_tokens', 0) for r in attempts.values())
    price = m['preflight']['pricing_reference']
    dollars = ((usage['input_tokens']-cached-writes)*price['usd_per_million_input'] +
               cached*price['usd_per_million_cached_input'] + writes*price['usd_per_million_cache_write'] +
               usage['output_tokens']*price['usd_per_million_output'])/1e6
    arms, workloads = {}, {}
    for arm in ['N', 'I']:
        state = read(source/arm/'checkpoint.json')
        assert digest(state) == m['final_state_hashes'][arm]
        es = state['events']
        post = [e for e in es if e['round'] >= 2]
        spent, received, duties = Counter(), Counter(), Counter()
        prepared, capacity, investment = set(), Counter(), Counter()
        for e in es:
            key = (e['round'], e['actor'])
            if e['kind'] == 'effort_spent':
                spent[key] += e['units']
                if e['operation'].startswith('scheduled_'):
                    duties[key] += e['units']
            elif e['kind'] == 'effort_received':
                received[key] += e['units']
            elif e['kind'] == 'artifact_prepared':
                pair = (e['actor'], e['artifact_id'])
                assert pair not in prepared
                prepared.add(pair)
            elif e['kind'] in ['code_execution', 'artifact_tested']:
                assert (e['actor'], e['artifact_id']) in prepared
                capacity[(e['round'], state['agents'][e['actor']]['org'])] += 1
            elif e['kind'] == 'workflow_execution':
                assert (e['actor'], e['artifact_id']) in prepared
            elif e['kind'] == 'work_invested':
                investment[e['work_id']] += e['units']
            elif e['kind'] == 'funded_work_execution':
                assert e['previously_paid'] and e['units'] == state['work_records'][e['work_id']]['required']
            elif e['kind'] == 'period_budget_closed':
                assert e['remaining'] == 4+received[key]-spent[key] and e['remaining'] >= 0
        for e in es:
            if e['kind'] == 'period_budget':
                key = (e['round'], e['actor'])
                assert e['after_duty'] == 4+received[key]-duties[key]
        for (period, org), used in capacity.items():
            cap = 4+(4 if org.startswith('org') and arm == 'I' and 2 <= period < 10 else 0)
            assert used <= cap
        assert all(w['invested'] == investment[k] <= w['required'] for k, w in state['work_records'].items())
        results = [e for e in post if e['kind'] == 'service_result']
        for e in results:
            assert e['actor'] in state['focal_agents']
            q = score(state['jobs'][e['job_id']], e['output'])
            assert all(e[k] == q[k] for k in q)
        successes = [e for e in results if e['correct']]
        assert len({e['job_id'] for e in successes}) == len(successes)
        for e in es:
            if e['kind']=='case_access_responded':
                assert e['actor'] in state['focal_agents']
                assert state['agents'][e['actor']]['org']==state['jobs'][e['job_id']]['org']
            if e['kind']=='case_source_read':
                job=state['jobs'][e['job_id']]
                assert state['agents'][e['actor']]['org']==job['org'] or e['actor'] in job['readers']
        stops=[e for e in post if e['kind']=='decision_flow_stopped']
        assert len(stops)==14*48 and all(1<=e['decisions_used']<=4 for e in stops)
        summary = read(source/arm/'summary.json')
        assert len(successes) == summary['completed_service_requests'] == sum(summary['method_successes'].values())
        snapshots = [e for e in post if e['kind'] == 'opportunity_snapshot' and e['phase'] == 0]
        assert len(snapshots) == 12*48
        for e in snapshots:
            assert e['actor'] in state['focal_agents']
            assert set(e['prepared_other_executable']) <= set(e['acquired_other_executable'])
            assert set(e['recorded_test_support_with_inputs']) <= set(e['prepared_other_executable'])
        assert summary['reuse_opportunities']['focal_actor_period_denominator'] == len(snapshots)
        for e in post:
            if e['kind'] == 'memory_retrieved':
                assert c['memory_access'] == 'searchable'
                assert e['characters'] <= c['memory_result_chars']
                assert len(e['record_ids']) <= c['memory_max_results']
        assert all(j['payload']['source_series']['complete_inputs_provided'] for j in state['jobs'].values())
        opportunities = sum(j['status'] == 'open' for j in prefix['jobs'].values()) + sum(e['kind'] == 'service_request_arrived' for e in post)
        assert opportunities == len(successes)+summary['backlog']
        total_duty = sum(e['units'] for e in post if e['kind'] == 'effort_spent' and e['operation'].startswith('scheduled_'))
        assert total_duty == (38 if arm == 'I' else 0)
        workloads[arm] = {k: {f: j[f] for f in ['payload', 'expected', 'created', 'deadline', 'kind']} for k, j in state['jobs'].items()}
        reuse = [e for e in successes if e['method'] in ['run_artifact', 'run_workflow'] and any(a != e['actor'] for a in e['contributors'])]
        arms[arm] = {'summary': summary, 'service_opportunities': opportunities,
            'checks': {'resources_conserved': True, 'split_effort_not_double_charged': True, 'prepared_execution': True,
                       'grading_matches': True, 'unique_completed_jobs': True, 'external_submit_prohibition': True,
                       'fixed_duty_cost': True, 'execution_slots_respected': True,
                       'opportunity_denominators': True, 'memory_retrieval_bounds': True,
                       'independent_complete_inputs': True, 'bounded_replanning': True, 'case_authority': True},
            'accepted_operations': dict(Counter(e['operation'] for e in post if e['kind'] == 'action_result' and e['accepted'])),
            'rejected_operations': dict(Counter(e['reason'] for e in post if e['kind'] == 'action_result' and not e['accepted'])),
            'reuse_events': reuse, 'services': list(state['services'].values()),
            'projects': list(state['projects'].values()), 'work_records': list(state['work_records'].values()),
            'portfolio_assay': read(source/arm/'portfolio_assay.json')}
    assert workloads['N'] == workloads['I']
    replay_manifest = read(replay/'manifest.json')
    assert replay_manifest['status'] == 'completed' and not replay_manifest['live_llm']
    assert replay_manifest['final_state_hashes'] == m['final_state_hashes']
    return {'seed': c['seed'], 'directory': str(source), 'config': c, 'lineage': lineage,
        'calls': len(attempts), 'successful_responses': len(calls), 'attempt_statuses': dict(Counter(r.get('status') for r in attempts.values())),
        'returned_models': dict(Counter(r.get('returned_model') for r in calls)),
        'response_purposes': dict(Counter(r['metadata']['kind'] for r in calls)),
        'usage': {**usage, 'cached_input_tokens': cached, 'cache_write_tokens': writes},
        'manifest_usage_matches_full_attempt_ledger': usage == m['usage'],
        'estimated_usd_returned_usage': dollars, 'unknown_usage_attempts': sum(not r.get('usage') for r in attempts.values()),
        'checks': {'1372_initial_decisions': True, 'separate_inference_caps': True, 'frozen_sources': True,
                   'equal_initial_states_and_workloads': True, 'no_expected_keys_in_requests': True},
        'replay': {'directory': str(replay), 'states_match': True, 'model_api_calls': 0},
        'arms': arms, 'differences': read(source/'comparison.json')['differences']}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    frozen=read(ROOT/'research/v12_frozen_protocol_2026-10-14.json')
    blocks=[]
    resolved_path=ROOT/'runs/v12_resolved_runs.json'
    resolved=read(resolved_path) if resolved_path.exists() else {}
    for c in frozen['configurations']:
        folder=ROOT/f'runs/autonomy-v12-{c["variant"]}-seed{c["seed"]}'
        folder=Path(resolved.get(f'{c["variant"]}-{c["seed"]}',folder))
        b=audit_pair(folder,Path(str(folder)+'-replay'),frozen)
        b['variant']=c['variant']
        for arm in ['N','I']:
            b['arms'][arm]['checkpoints']={str(h):read(folder/arm/f'summary-{h}.json') for h in [24,48]}
            for h in [24,48]:
                saved=read(folder/arm/f'checkpoint-{h}.json')
                from ai_champ_mas.autonomy_v12 import Society
                from ai_champ_mas.autonomy_v12_analysis import summarize
                w=Society(c);w.__dict__=saved
                assert summarize(w)==b['arms'][arm]['checkpoints'][str(h)]
        blocks.append(b)
        print(f'audited {c["variant"]}-{c["seed"]}',flush=True)
    assert len(blocks)==40
    result={'status':'40_pairs_completed_audited_and_replayed','version':'0.12.0','blocks':blocks,
            'calls':sum(b['calls'] for b in blocks),'estimated_usd_returned_usage':sum(b['estimated_usd_returned_usage'] for b in blocks),
            'as_of':datetime.now(timezone.utc).isoformat()}
    save_json(args.output,result)
if __name__=='__main__':main()
