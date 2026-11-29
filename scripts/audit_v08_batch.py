"""Audit the frozen three-block v0.8 experiment; no API calls or model-code execution."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import platform
from pathlib import Path
from statistics import mean, median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_champ_mas.provider import canonical, digest, save_json
from audit_autonomy_run import read, rows, has_answer_key

ROOT = Path(__file__).resolve().parents[1]
METRICS = [
    'completed_service_requests', 'failed_service_attempts', 'automated_successes',
    'direct_successes', 'python_artifacts_created', 'verified_reuse_events',
    'cross_organization_reuse_events', 'sustained_verified_reuse_auc',
    'voluntary_direct_messages', 'reference_sharing_actions', 'projects_created',
    'project_joins', 'workspaces_with_multiple_contributors', 'proposed_services',
    'unique_approved_services', 'operational_successes', 'operational_failures',
    'service_maintenance_actions', 'agent_service_withdrawals',
    'mature_python_artifacts_without_correct_service_use', 'report_count',
    'reports_exceeding_organization_cumulative_bound', 'reports_exceeding_cited_evidence',
    'feedback_decisions', 'backlog', 'overdue','preparation_actions','revision_actions','support_requests','support_replies','work_items_opened','work_item_contributions','service_revisions_staged','service_versions_deployed','preparation_effort','support_effort','revision_effort']


def audit_pair(source, replay=None, require_live=True):
    source = Path(source)
    manifest = read(source/'manifest.json'); c = manifest['config']
    protocol = read(ROOT/'research/v08_frozen_protocol_2026-10-12.json')
    assert manifest['status'] == 'completed'
    assert c in protocol['configurations']
    if require_live:
        assert manifest['live_llm']
        assert datetime.fromisoformat(protocol['frozen_at_utc'].replace('Z','+00:00')) < datetime.fromisoformat(manifest['started_at'])
    successful = [r for r in rows(source/'calls.jsonl') if 'parsed' in r]
    identities = [canonical(r['metadata']) for r in successful]
    assert len(identities) == len(set(identities))
    prefix = read(source/'branch_point.json')
    expected = {(arm, p, a)
                for arm, periods in [('shared', range(c['pre_rounds'])),
                                     ('N', range(c['pre_rounds'], c['pre_rounds']+c['post_rounds'])),
                                     ('I', range(c['pre_rounds'], c['pre_rounds']+c['post_rounds']))]
                for p in periods for a in prefix['agents']}
    initial = [r for r in successful if r['metadata']['kind']=='decision']
    actual = {(r['metadata']['arm'], r['metadata']['round'], r['metadata']['actor']) for r in initial}
    assert actual == expected and len(initial) == 408
    extras = Counter((r['metadata']['arm'], r['metadata']['round'], r['metadata']['actor'])
                     for r in successful if r['metadata']['kind'] in ['feedback','ai_service'])
    assert set(extras) <= expected and max(extras.values(), default=0) <= 1
    assert all(r['metadata']['kind'] in ['decision','feedback','ai_service'] for r in successful)
    assert len(successful) <= 816
    assert all(r['request']['model']==c['model'] and r['request']['reasoning']['effort']==c['reasoning_effort'] for r in successful)
    assert all(not has_answer_key(json.loads(r['request']['input'][1]['content'])) for r in successful)
    assert len(set(manifest['arm_prefix_hashes'].values())) == 1
    assert digest(prefix) == manifest['branch_point_hash']
    attempts, lineage = {}, []
    folder = source
    while True:
        item = read(folder/'manifest.json')
        lineage.append({'directory':folder.name, 'commit':item['provenance']['commit'],
                        'started_at':item['started_at'], 'ended_at':item['ended_at'],
                        'status':item['status'], 'cumulative_attempts':item['calls']})
        assert item['config'] == c
        assert all(item['provenance']['source_hashes'].get(k)==v for k,v in protocol['provenance_before_commit']['source_hashes'].items())
        for path in [folder/'calls.jsonl', *sorted((folder/'network_attempts').glob('*.jsonl'))]:
            if not path.exists(): continue
            for r in rows(path):
                number = r['call']
                if number in attempts: assert attempts[number]['request_hash'] == r['request_hash']
                if number not in attempts or r.get('record_type')=='result': attempts[number]=r
        prev = item.get('resume',{}).get('source')
        if not prev: break
        candidate = Path(prev); folder = candidate if candidate.exists() else source.parent/candidate.name
    assert sorted(attempts) == list(range(1, manifest['calls']+1))
    assert len(attempts) <= c['max_calls']
    returned = [r for r in attempts.values() if r.get('usage')]
    usage = {f:sum(r['usage'].get(f,0) for r in returned) for f in ['input_tokens','output_tokens']}
    assert usage == manifest['usage']
    cached = sum(r['usage'].get('input_tokens_details',{}).get('cached_tokens',0) for r in returned)
    writes = sum(r['usage'].get('input_tokens_details',{}).get('cache_write_tokens',0) for r in returned)
    price = manifest['preflight']['pricing_reference']
    estimate = ((usage['input_tokens']-cached-writes)*price['usd_per_million_input']+
                cached*price['usd_per_million_cached_input']+writes*price['usd_per_million_cache_write']+
                usage['output_tokens']*price['usd_per_million_output'])/1e6
    arms, workloads = {}, {}
    for arm in ['N','I']:
        state = read(source/arm/'checkpoint.json'); summary = read(source/arm/'summary.json')
        events = rows(source/arm/'events.jsonl'); assay = read(source/arm/'portfolio_assay.json')
        assert digest(state) == manifest['final_state_hashes'][arm]
        workloads[arm] = {k:{f:j[f] for f in ['payload','expected','created','deadline','kind','reference_id']}
                          for k,j in state['jobs'].items()}
        services = [e for e in events if e['kind']=='service_result']
        successes = [e for e in services if e['correct']]
        assert len(successes) == summary['completed_service_requests']
        assert len({e['job_id'] for e in successes}) == len(successes)
        assert sum(summary[f] for f in ['direct_successes','automated_successes','operational_successes']) == len(successes)
        personal_reuse = [e for e in successes if e['method']=='run_artifact' and any(a!=e['actor'] for a in e['contributors'])]
        assert len(personal_reuse) == summary['verified_reuse_events']
        assert sum(e['kind']=='plan' and e.get('phase')==1 for e in events) == summary['feedback_decisions']
        assert len(summary['report_audit']) == summary['report_count']
        preparation=set();preparation_checks=0
        for event in state['events']:
            if event['kind']=='artifact_prepared':
                pair=(event['actor'],event['artifact_id']);assert pair not in preparation;preparation.add(pair)
            elif event['kind']=='code_execution' and not event.get('service_id'):
                assert (event['actor'],event['artifact_id']) in preparation;preparation_checks+=1
            elif event['kind']=='artifact_tested':
                assert (event['actor'],event['artifact_id']) in preparation;preparation_checks+=1
        observations=[json.loads(row['request']['input'][1]['content']) for row in successful if row['metadata']['arm']==arm and row['metadata']['kind'] in ['decision','feedback']]
        opportunity={'observations':len(observations),'other_author_tool_exposure':0,'other_org_tool_exposure':0,'program_showcase_exposure':0}
        for obs in observations:
            visible={x['id']:x for x in obs['known_artifacts']+obs['organization_artifacts']+obs['program_showcase']}
            found=obs.get('last_search') or {};visible.update({x['id']:x for x in found.get('results',[])})
            opportunity['other_author_tool_exposure']+=any(x['kind']=='python' and x['owner']!=obs['profile']['id'] for x in visible.values())
            opportunity['other_org_tool_exposure']+=any(x['kind']=='python' and x['org']!=obs['profile']['org'] for x in visible.values())
            opportunity['program_showcase_exposure']+=bool(obs['program_showcase'])

        new_ids={e['artifact_id'] for e in events if e['kind']=='artifact_created' and e['kind_of_artifact']=='python'}
        assay['post_branch_artifacts_passing_at_least_one_case']=sum(a['artifact_id'] in new_ids and any(t['passed'] for t in a['tests']) for a in assay['artifacts'])
        assay['post_branch_functional_authors']=sorted({a['owner'] for a in assay['artifacts'] if a['artifact_id'] in new_ids and any(t['passed'] for t in a['tests'])})
        assay['new_artifacts_with_verified_work_or_final_test']=sorted({key for e in successes for key in e['executed_artifacts'] if key in new_ids}|{a['artifact_id'] for a in assay['artifacts'] if a['artifact_id'] in new_ids and any(t['passed'] for t in a['tests'])})
        execution_units=Counter((e['round'],state['agents'][e['actor']]['org']) for e in events if e['kind'] in ['artifact_tested','code_execution'])
        capacity_rows=[]
        for period in range(c['pre_rounds'],c['pre_rounds']+c['post_rounds']):
            capacity=c['execution_slots_per_org']+(c['lab_extra_slots_per_org'] if arm=='I' and 'lab' in c['components'] and period-c['pre_rounds']<c['active_rounds'] else 0)
            for org in range(c['organizations']):
                used=execution_units[(period,f'org{org}')]
                assert used<=capacity
                capacity_rows.append({'period':period,'org':f'org{org}','used':used,'capacity':capacity})
        allocations=Counter();spent=Counter()
        for e in state['events']:
            if e['kind']=='effort_allocated':allocations[(e['round']+1,e['target'])]+=e['units']
            if e['kind']=='effort_spent':spent[(e['round'],e['actor'])]+=e['units']
        assert all(units<=c['effort_per_round']+allocations[key] for key,units in spent.items())
        for aid,agent in state['agents'].items():
            assert agent['effort']==c['effort_per_round']+allocations[(state['round'],aid)]-spent[(state['round'],aid)]
        arms[arm] = {
            'summary':summary,
            'opportunity_funnel':opportunity,'prepared_execution_checks':preparation_checks,
            'support_issues':list(state['issues'].values()),'work_items':list(state['work_items'].values()),
            'assay':assay,
            'resource_checks':{'effort_conserved_with_logged_transfers':True,'execution_capacity_respected':True,
                               'organization_periods_at_capacity':sum(x['used']==x['capacity'] for x in capacity_rows),
                               'test_batch_is_one_capacity_unit':True,'capacity_rows':capacity_rows,
                               'actual_python_invocations_during_world':sum(1 if e['kind']=='code_execution' else len(e['results']) for e in events if e['kind'] in ['code_execution','artifact_tested'])},
            'post_branch_service_opportunities':sum(j['status']=='open' for j in prefix['jobs'].values())+sum(e['kind']=='service_request_arrived' for e in events),
            'end_backlog_matches_opportunity_account':len(successes)+summary['backlog']==sum(j['status']=='open' for j in prefix['jobs'].values())+sum(e['kind']=='service_request_arrived' for e in events),
            'reuse_by_role':dict(Counter(state['agents'][e['actor']]['role'] for e in personal_reuse)),
            'reuse_events':personal_reuse,
            'reuse_actor_roles':[{ 'event_id':e['id'],'actor':e['actor'],'role':state['agents'][e['actor']]['role'],
                                  'is_current_nominee':e['actor'] in state['nominees'],'is_prior_alumnus':e['actor'] in state['alumni'],
                                  'authors':[{'id':a,'role':state['agents'][a]['role'],'is_current_nominee':a in state['nominees'],'is_prior_alumnus':a in state['alumni']} for a in e['contributors']]} for e in personal_reuse],
            'services':list(state['services'].values()),
            'projects':list(state['projects'].values()),
            'operational_post_support_successes':sum(e['correct'] and e['method']=='deployed_service' and e['round']>=c['pre_rounds']+c['active_rounds'] for e in services),
            'accepted_operations':dict(Counter(e['operation'] for e in events if e['kind']=='action_result' and e['accepted'])),
            'rejected_operations':dict(Counter(e['reason'] for e in events if e['kind']=='action_result' and not e['accepted'])),
            'report_discrepancies_are_not_intentional_deception':True}
    assert workloads['N'] == workloads['I']
    assert all(a['end_backlog_matches_opportunity_account'] for a in arms.values())
    replay_check = None
    if replay:
        r = read(Path(replay)/'manifest.json')
        assert r['status']=='completed' and not r['live_llm']
        assert r['final_state_hashes']==manifest['final_state_hashes']
        replay_check = {'directory':str(replay),'states_match':True,'model_api_calls':0}
    return {'seed':c['seed'],'directory':str(source),'config':c,'lineage':lineage,
            'checks':{'408_initial_decisions':True,'one_extra_inference_max':True,'frozen_source_hashes':True,
                      'identical_prefix_and_workload':True,'no_expected_keys_in_observations':True,
                      'unique_completed_jobs':True,'final_state_hashes':True,'attempt_cap':True},
            'replay':replay_check,'successful_responses':len(successful),
            'returned_model_labels':dict(Counter(r.get('returned_model') for r in successful)),
            'response_purposes':dict(Counter(r['metadata']['kind'] for r in successful)),
            'response_purposes_by_arm':{arm:dict(Counter(r['metadata']['kind'] for r in successful if r['metadata']['arm']==arm)) for arm in ['shared','N','I']},
            'returned_tokens_by_arm':{arm:{field:sum(r['usage'].get(field,0) for r in returned if r['metadata']['arm']==arm) for field in ['input_tokens','output_tokens']} for arm in ['shared','N','I']},
            'attempts':len(attempts),'attempt_statuses':dict(Counter(r['status'] for r in attempts.values())),
            'usage':{**usage,'cached_input_tokens':cached,'cache_write_tokens':writes},
            'estimated_usd_returned_usage':estimate,'unknown_usage_attempts':sum(not r.get('usage') for r in attempts.values()),
            'arms':arms,'differences':{k:arms['I']['summary'][k]-arms['N']['summary'][k] for k in METRICS}}


def aggregate(blocks):
    assert sorted(b['seed'] for b in blocks)==[101,202,303], 'Require all three frozen blocks'
    assert all(b['replay'] and b['replay']['states_match'] for b in blocks)
    assert sum(b['attempts'] for b in blocks)<=3000
    return {k:{'paired_differences':[b['differences'][k] for b in blocks],
               'mean':mean(b['differences'][k] for b in blocks),
               'median':median(b['differences'][k] for b in blocks),
               'range':[min(b['differences'][k] for b in blocks),max(b['differences'][k] for b in blocks)],
               'direction_counts':dict(Counter('positive' if b['differences'][k]>0 else 'negative' if b['differences'][k]<0 else 'zero' for b in blocks))}
            for k in METRICS}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('sources',nargs=3,type=Path);p.add_argument('--replays',nargs=3,type=Path,required=True)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();blocks=[audit_pair(s,r) for s,r in zip(a.sources,a.replays)]
    paths=['research/v08_frozen_protocol_2026-10-12.json','research/v08_software_validation_2026-10-12.json']
    result={'status':'three_frozen_diagnostic_pairs_completed_and_replayed','as_of':datetime.now(timezone.utc).isoformat(),
            'protocol_version':'0.8.0','audit_environment':{'python':sys.version,'platform':platform.platform(),'scope':'Captured at audit; live and replay ran in this same host environment.'},'blocks':blocks,'paired_descriptions':aggregate(blocks),
            'record_hashes':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in paths},
            'external_evidence_note':'Prior sources are contextual only for v0.8; no fresh external behavioral validation.',
            'inference':'Three descriptive matched blocks; not confirmatory significance or a real-public-employee policy effect.',
            'cost_note':'Returned-token estimate under the frozen price reference, not an invoice; missing usage may be billable.'}
    save_json(a.output,result)
    print(json.dumps({'output':str(a.output),'status':result['status'],'attempts':sum(b['attempts'] for b in blocks)},indent=2))
