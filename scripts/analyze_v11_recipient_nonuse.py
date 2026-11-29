"""Audit every recipient of another author's executable in the frozen v0.11 runs."""
from collections import Counter
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import save_json,digest

def read(p):return json.loads(Path(p).read_text())

def main():
    batch=read(ROOT/'research/live_autonomy_v11_2026-10-13.json')
    records=[];sources={}
    for block in batch['blocks']:
        folder=ROOT/Path(block['directory'])
        ledger=folder/'calls.jsonl'
        calls=[(n,r) for n,line in enumerate(ledger.read_text().splitlines(),1) if 'parsed' in (r:=json.loads(line))]
        sources[str(ledger.relative_to(ROOT))]=digest(ledger.read_text())
        for arm in ['N','I']:
            cp=folder/arm/'checkpoint.json';state=read(cp);sources[str(cp.relative_to(ROOT))]=digest(state)
            es=state['events'];focal=set(state['focal_agents']);end=state['round']
            for key,art in state['artifacts'].items():
                if art['kind'] not in ['python','workflow']:continue
                for aid in sorted(focal-{art['owner']}):
                    receipts=[e for e in es if e['kind']=='message_received' and e['actor']==aid and key in e.get('artifact_ids',[])]
                    assert (key in state['agents'][aid]['known_artifacts'])==bool(receipts), 'Unaccounted executable acquisition path'
                    if not receipts:continue
                    start=min(e['round'] for e in receipts);family=next(t['families'][0] for t in art['tests'] if t.get('families'))
                    post=[e for e in es if e['actor']==aid and e['round']>=start]
                    plans={(e['round'],e['phase']):e for e in post if e['kind']=='plan'}
                    decisions=[];job_first={}
                    for n,r in calls:
                        m=r['metadata']
                        if m['arm']!=arm or m['actor']!=aid or m['round']<start or m['kind'] not in ['decision','feedback']:continue
                        o=json.loads(r['request']['input'][1]['content']);p=r['parsed'];plan=plans[(m['round'],m['phase'])]
                        actions=[e for e in post if e['kind']=='action_result' and e['round']==m['round'] and e['phase']==m['phase']]
                        visible=next((x for x in o['known_artifacts'] if x['id']==key),None)
                        queue=[j for j in o['organization_queue'] if j['kind']==family and j['claim'] in [None,aid]]
                        inspected=[x for x in o['inspected_payloads'] if state['jobs'][x['id']]['kind']==family and x.get('claim') in [None,aid]]
                        for jid in sorted({j['id'] for j in queue+inspected}):
                            if jid not in job_first:
                                job=state['jobs'][jid]
                                job_first[jid]={'job_id':jid,'first_call':r['call'],'first_line':n,'period':m['round'],'phase':m['phase'],
                                    'deadline':job['deadline'],'reference_id':job['reference_id'],'reference_known':job['reference_id'] in o['known_reference_ids'],
                                    'already_inspected':any(x['id']==jid for x in inspected),'claim':next((x.get('claim') for x in queue+inspected if x['id']==jid),None)}
                        decisions.append({'call':r['call'],'ledger_line':n,'period':m['round'],'post_period':m['round']-state['post_start']+1,'phase':m['phase'],'plan_event':plan['id'],
                            'resources':o['resources'],'artifact_id_visible':key in o['known_artifact_ids'],'code_visible':bool(visible and visible.get('content')==art['content']),
                            'observed_tests':visible['tests'] if visible else [],'context_omissions':o['omitted_for_context'],
                            'timely_matching_visible_queue':[j['id'] for j in queue if j['deadline']>=m['round']],
                            'timely_matching_inspected_jobs':[p['id'] for p in inspected if state['jobs'][p['id']]['deadline']>=m['round']],
                            'matching_visible_queue':queue,'matching_inspected_jobs':[x['id'] for x in inspected],
                            'known_reference_ids':o['known_reference_ids'],
                            'can_prepare_now':bool(visible and o['resources']['sandbox_ready'] and o['resources']['effort']>=1 and 'prepare_artifact' in o['operations']),
                            'chosen_plan':p,'action_results':actions,'observed_agenda':o['improvement_agenda'],
                            'observation_hash':digest(o)})
                    budgets=[e for e in post if e['kind']=='period_budget_closed'];stops=[e for e in post if e['kind']=='decision_flow_stopped']
                    collisions=[]
                    for dec in decisions:
                        failed=[e for e in dec['action_results'] if not e['accepted']]
                        stop=next((e for e in stops if e['round']==dec['period'] and e['phase']==dec['phase']),None)
                        if failed and stop and stop['reason']=='declined_followup' and stop['remaining_effort']>=1 and dec['phase']<3:
                            collisions.append({'call':dec['call'],'plan_event':dec['plan_event'],'failures':failed,'stop':stop,
                                'meaning':'Follow-up flag was chosen before current action outcome; no subsequent same-period decision observed this failure.'})
                    relevant=[e for e in post if e['kind'] not in ['plan','opportunity_snapshot','knowledge_attribution','period_budget','period_budget_closed']]
                    decisions_count=len(decisions)
                    rec={'seed':block['seed'],'arm':arm,'actor':aid,'artifact_id':key,'author':art['owner'],'family':family,
                        'ledger':str(ledger.relative_to(ROOT)),'checkpoint':str(cp.relative_to(ROOT)),
                        'first_receipt_world_period':start,'first_receipt_post_period':start-state['post_start']+1,'remaining_periods_including_receipt':end-start+1,
                        'receipts':receipts,'first_resources':decisions[0]['resources'],'sandbox_ready_at_end':state['agents'][aid]['sandbox_ready_at'],
                        'earliest_ready_if_requested_at_receipt':start+decisions[0]['resources']['sandbox_setup_delay'],
                        'new_matching_jobs_during_window':[{k:j[k] for k in ['id','created','deadline','reference_id']} for j in state['jobs'].values() if j['org']==state['agents'][aid]['org'] and j['kind']==family and start<=j['created']<=end],
                        'new_sandbox_request_events':[e for e in post if e['kind']=='sandbox_requested'],
                        'final_agenda':state['improvement_agendas'][aid],
                        'decisions':decisions,'candidate_matching_jobs':list(job_first.values()),'period_stops':stops,'recipient_events':relevant,
                        'summary':{'decision_observations':decisions_count,'code_visible_observations':sum(d['code_visible'] for d in decisions),'context_trimmed_observations':sum(bool(d['context_omissions']) for d in decisions),
                            'can_prepare_now_observations':sum(d['can_prepare_now'] for d in decisions),'compatible_queue_observations':sum(bool(d['matching_visible_queue']) for d in decisions),
                            'timely_matching_queue_observations':sum(bool(d['timely_matching_visible_queue']) for d in decisions),
                            'timely_matching_queue_or_inspected_observations':sum(bool(d['timely_matching_visible_queue'] or d['timely_matching_inspected_jobs']) for d in decisions),
                            'matching_inspected_observations':sum(bool(d['matching_inspected_jobs']) for d in decisions),
                            'initial_period_effort_total':sum(d['resources']['effort'] for d in decisions if d['phase']==0),
                            'spent_effort':sum(e['units'] for e in post if e['kind']=='effort_spent'),
                            'unused_effort':sum(e['remaining'] for e in budgets),'scheduled_duty_effort':sum(e['units'] for e in post if e['kind']=='effort_spent' and e['operation'].startswith('scheduled_')),
                            'accepted_operations':dict(Counter(e['operation'] for e in post if e['kind']=='action_result' and e['accepted'])),
                            'rejected_reasons':dict(Counter(e['reason'] for e in post if e['kind']=='action_result' and not e['accepted'])),
                            'correct_service_methods':dict(Counter(e['method'] for e in post if e['kind']=='service_result' and e['correct']))},
                        'failure_then_no_feedback':collisions}
                    assert len(budgets)==end-start+1
                    assert rec['summary']['initial_period_effort_total']==rec['summary']['spent_effort']+rec['summary']['unused_effort']
                    assert not [e for e in post if e['kind']=='artifact_prepared' and e['artifact_id']==key]
                    records.append(rec)
    assert len(records)==4
    out={'version':'0.11.0','analysis':'post_hoc_recipient_nonuse','api_calls':0,'selection':'All focal recipients of other-author executables in all six frozen arms; discovered from receipts, not selected by reason or success.',
         'limitations':['Public reasons and agenda statements are self-report, not latent motives.','Remaining time is observed after chosen actions and their results; it is not randomly assigned spare capacity.','Technical feasibility and retrospective code assays do not establish what a free actor would choose or a causal policy effect.'],
         'source_hashes':sources,'recipients':records}
    save_json(ROOT/'research/v11_recipient_nonuse_2026-10-13.json',out)
    for r in records:print(r['arm'],r['actor'],r['remaining_periods_including_receipt'],r['summary'])
if __name__=='__main__':main()
