"""Reconstruct v0.11 paths from every completed arm; descriptive, no API calls."""
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def read(path):
    return json.loads(Path(path).read_text())

def main():
    batch = read(ROOT/'research/live_autonomy_v11_2026-10-13.json')
    assert batch['status'] == 'three_v11_pairs_completed_audited_and_replayed'
    result = {'version':'0.11.0', 'selection':'All six completed arms, all qualifying event paths.',
              'limits':['Agenda text/status and public reasons are self-report, not motives or verified improvement.',
                        'Temporal paths do not identify a component-specific treatment mechanism.',
                        'Compared with v0.10, decision allowance, interface and access change together; compute is not matched.'],
              'blocks':[]}
    for b in batch['blocks']:
        folder = Path(b['directory'])
        calls = [r for l in (folder/'calls.jsonl').read_text().splitlines() if 'parsed' in (r:=json.loads(l))]
        observed = {(r['metadata']['arm'],r['metadata']['round'],r['metadata']['actor'],r['metadata']['phase']):
                    json.loads(r['request']['input'][1]['content']) for r in calls if r['metadata']['kind'] in ['decision','feedback']}
        for arm in ['N','I']:
            state=read(folder/arm/'checkpoint.json'); start=state['post_start']
            post=[e for e in state['events'] if e['round']>=start]
            focal=set(state['focal_agents']); alumni=set(state['alumni'])
            latest={}; histories={a:[] for a in state['agents']}; contextual=[]
            for e in state['events']:
                a=e['actor']
                if e['kind']=='plan':latest[a]=e
                if e['round']<start:continue
                if e['kind'] not in ['action_result','service_result','artifact_created','artifact_tested','case_access_requested','case_access_responded','case_source_read','improvement_agenda_updated']:continue
                plan=latest.get(a)
                obs=observed.get((arm,e['round'],a,plan['phase'])) if plan else None
                row={'event':e,'plan_event':plan['id'] if plan else None,'public_reason_self_report':plan['proposal']['brief_reason'] if plan else None,
                     'observed_agenda':obs['improvement_agenda'] if obs else None}
                histories[a].append(row)
                if e['kind'] in ['artifact_created','artifact_tested','case_access_requested','case_access_responded','case_source_read']:
                    contextual.append(row)
                if e['kind']=='service_result' and e['method']=='submit_ai':
                    assert obs and e['job_id'] in obs['ai_drafts_by_job']
                    assert obs['ai_drafts_by_job'][e['job_id']]['id']==e['ai_source_event']
                if e['kind']=='case_access_requested':
                    assert obs and e['job_id'] in {x['id'] for x in obs['public_problem_directory']}
                if e['kind']=='case_access_responded':
                    r=state['access_requests'][e['request_id']]
                    assert r['created']<e['round'] and a in focal and state['agents'][a]['org']==r['org']
            access_paths=[]
            for key,req in state['access_requests'].items():
                responses=[e for e in state['events'] if e['kind']=='case_access_responded' and e['request_id']==key]
                reads=[e for e in state['events'] if e['kind']=='case_source_read' and e['actor']==req['requester'] and e['job_id']==req['job_id'] and e['round']>=req['created']]
                access_paths.append({'request':req,'responses':responses,'subsequent_source_reads':reads})
            actor_paths=[]
            for a in state['agents']:
                rows=histories[a]
                actor_paths.append({'actor':a,'external':a in alumni,'nominee':a in state['nominees'],
                    'agenda_history_scope':'shared preperiods and postperiods; post-start is2',
                    'agenda_updates':state['agenda_history'][a],
                    'accepted_operations':dict(Counter(x['event']['operation'] for x in rows if x['event']['kind']=='action_result' and x['event']['accepted'])),
                    'artifact_events':[x for x in rows if x['event']['kind'] in ['artifact_created','artifact_tested']],
                    'correct_results':[x['event']['id'] for x in rows if x['event']['kind']=='service_result' and x['event']['correct']]})
            diffusion=[]
            for key,a in state['artifacts'].items():
                if a['kind'] not in ['python','workflow']:continue
                correct=[e for e in post if e['kind']=='service_result' and e['correct'] and key in e['executed_artifacts']]
                diffusion.append({'artifact_id':key,'owner':a['owner'],'kind':a['kind'],'parents':a['parents'],
                    'created_world_period':a['created'],'created_post_period':a['created']-start+1,'scope_at_end':a['scope'],
                    'known_by':[aid for aid,actor in state['agents'].items() if key in actor['known_artifacts']],
                    'prepared_by':sorted({e['actor'] for e in state['events'] if e['kind']=='artifact_prepared' and e['artifact_id']==key}),
                    'correct_use_event_ids':[e['id'] for e in correct], 'correct_users':dict(Counter(e['actor'] for e in correct)),
                    'message_transfers':[{k:e.get(k) for k in ['id','round','kind','actor','sender','target','source_event']} for e in post if e['kind'] in ['message_sent','message_received'] and key in e.get('artifact_ids',[])]})
            budgets=[e for e in post if e['kind']=='period_budget_closed' and e['actor'] in focal]
            stops=[e for e in post if e['kind']=='decision_flow_stopped' and e['actor'] in focal]
            plans=[e for e in post if e['kind']=='plan']
            rejections=[e for e in post if e['kind']=='action_result' and not e['accepted']]
            collisions=[e for e in rejections if e.get('target') in state['jobs'] and state['jobs'][e['target']]['status']=='completed' and e.get('reason') in ['job already completed; use current queue','job already completed; choose from the current open queue','job is not open; completed evidence is historical']]
            # Exact reason strings are preserved. This conservative candidate set is not all coordination costs.
            result['blocks'].append({'seed':b['seed'],'arm':arm,'directory':str(folder),
                'summary':{k:b['arms'][arm]['summary'][k] for k in ['completed_service_requests','method_successes','verified_ai_user_auc','nonparticipant_sustained_reuse_auc','python_artifacts_created','workflow_artifacts_created','verified_reuse_events','projects_created','decision_flow','case_access','focal_remaining_effort']},
                'focal_stops_by_reason':dict(Counter(e['reason'] for e in stops)),
                'focal_remaining_effort':sum(e['remaining'] for e in budgets),
                'focal_stops_with_at_least_two_effort':dict(Counter(e['reason'] for e in stops if e['remaining_effort']>=2)),
                'plan_count_by_phase':dict(Counter(e['phase'] for e in plans)),
                'rejected_reason_counts':dict(Counter(e['reason'] for e in rejections)),
                'closed_job_rejection_candidates':collisions,
                'executable_diffusion':diffusion,'access_paths':access_paths,'actor_paths':actor_paths,'contextual_events':contextual,
                'checks':{'AI_drafts_same_job_observed':True,'requested_cases_in_directory':True,'response_after_request_by_authorized_org':True}})
    path=ROOT/'research/v11_dynamics_analysis_2026-10-13.json'
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(path)

if __name__=='__main__':main()
