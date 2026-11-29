import json,re
from pathlib import Path
from collections import Counter,defaultdict
R=Path(__file__).resolve().parents[1]
batch=json.loads((R/'research/live_autonomy_v10_2026-10-13.json').read_text())
rows=[];examples=[];lexical=[];collision_examples=[];all_plans=[];recurrence=[];all_obs=Counter()
patterns={'investment_terms':r'\b(automat\w*|reus\w*|python|script\w*|workflow\w*|tool\w*|develop\w*|build\w*)\b','time_cost':r'\b(time|effort|budget|cost\w*|remaining|unit\w*)\b','long_horizon':r'\b(future|long.term|repeat\w*|recurr\w*|invest\w*|amort\w*|subsequent)\b'}
for block in batch['blocks']:
 folder=R/block['directory']; observations={}; calls={}
 for num,line in enumerate((folder/'calls.jsonl').open(),1):
  row=json.loads(line);meta=row['metadata']
  if 'parsed' in row and meta['kind'] in ['decision','feedback']:
   key=(meta['arm'],meta['round'],meta['actor'],0 if meta['kind']=='decision' else 1)
   observations[key]=json.loads(row['request']['input'][1]['content'])
   if meta['arm'] != 'shared':
    all_obs['all_observations']+=1;all_obs['trimmed']+=bool(observations[key]['omitted_for_context'])
   calls[key]={'call':row['call'],'line':num,'path':str(folder/'calls.jsonl')}
 for arm in ['N','I']:
  state=json.loads((folder/arm/'checkpoint.json').read_text());start=state['post_start'];focal=set(state['focal_agents']);nominees=set(state['nominees']);events=[e for e in state['events'] if e['round']>=start]
  if arm == 'N':
   jobs=[j for j in state['jobs'].values() if j['created']>=start]
   successors=[j for j in jobs if j['payload']['source_series'].get('previous_job_id')]
   fractions=[]
   for j in successors:
    prev=state['jobs'][j['payload']['source_series']['previous_job_id']]
    fractions.append(sum(prev['expected'].get(k)==v for k,v in j['expected'].items())/len(j['expected']))
   recurrence.append({'seed':block['seed'],'new_jobs':len(jobs),'successors':len(successors),'mean_fraction_answer_entries_unchanged':sum(fractions)/len(fractions),'entire_answer_unchanged':sum(f==1 for f in fractions),'record_counts':sorted(set(j['record_count'] for j in jobs))})
  close={(e['round'],e['actor']):e for e in events if e['kind']=='period_budget_closed'}
  lastphase={};plans=[];collisions=[];bytype=Counter();invalidai=Counter();groups=defaultdict(Counter);openqueues=[];frames=[]
  for e in events:
   if e['kind']=='plan':
    aid=e['actor'];key=(arm,e['round'],aid,e['phase']);obs=observations[key];p=e['proposal'];isfocal=aid in focal
    record={'seed':block['seed'],'arm':arm,'event_id':e['id'],'period':e['round'],'actor':aid,'phase':e['phase'],'focal':isfocal,'nominee':aid in nominees,'profile_priority':obs['profile']['working_priority'],'effort_at_decision':obs['resources']['effort'],'period_end_effort':close[(e['round'],aid)]['remaining'],'open_jobs_at_decision':obs['open_job_count'],'sandbox_ready':obs['resources']['sandbox_ready'],'operations':[x['operation'] for x in p['plan']],'request_followup':p['request_followup'],'brief_reason':p['brief_reason'],'project_state':p['project_state'],'memory_note':p['memory_note'],**calls[key]}
    plans.append(record);all_plans.append(record);lastphase[(e['round'],aid)]=e['phase']
    group='focal_nominee' if aid in nominees else 'focal_other' if isfocal else 'external'
    text=' '.join([p['brief_reason'],p['memory_note'],*p['project_state'].values()])
    groups[group]['plans']+=1
    for name,pat in patterns.items():
     if re.search(pat,text,re.I):groups[group][name]+=1
    for st in p['plan']:
     if st['operation'] in ['write_artifact','invest_work']:
      bytype[(group,st['operation'],st['artifact_kind'],st['draft_operation'])]+=1
    if isfocal and e['phase']==0:
     openqueues.append(obs['open_job_count']);frames.append(obs)
    if isfocal and re.search(patterns['investment_terms'],text,re.I):lexical.append(record)
   elif e['kind']=='action_result' and not e['accepted']:
    aid=e['actor'];key=(arm,e['round'],aid,e['phase']);obs=observations[key]
    if 'already completed' in e['reason'] or 'job is not open' in e['reason']:
     target=e['target'];target=state['work_records'][target]['step']['target'] if target in state['work_records'] else target
     if target in state['jobs']:
      j=state['jobs'][target];visible_open={x['id'] for x in obs['organization_queue']+obs['inspected_payloads']}
      item={'seed':block['seed'],'arm':arm,'event_id':e['id'],'period':e['round'],'actor':aid,'phase':e['phase'],'operation':e['operation'],'reason':e['reason'],'job':target,'completed_by':j.get('completed_by'),'completed_period':j.get('completed_period'),'same_period_completion':j.get('completed_period')==e['round'],'visible_as_open_in_decision':target in visible_open,'period_end_effort':close[(e['round'],aid)]['remaining'],'other_actor_completed':j.get('completed_by')!=aid,**calls[key]}
      collisions.append(item)
    if e['reason']=='observe an AI draft for this job before assisted submission':
     resp=obs.get('ai_response');invalidai['total']+=1
     invalidai['none_observed']+=resp is None
     invalidai['wrong_job']+=resp is not None and resp.get('job_id')!=e['target']
  for period in range(start,state['round']+1):
   for aid in focal:
    remaining=close[(period,aid)]['remaining'];phase=lastphase[(period,aid)];obs=observations[(arm,period,aid,phase)]
    group='nominee' if aid in nominees else 'other'
    groups[group]['actor_periods']+=1;groups[group]['remaining']+=remaining
    groups[group]['remaining_ge2']+=remaining>=2;groups[group]['remaining_ge3']+=remaining>=3
    groups[group]['last_was_feedback']+=phase==1
    groups[group]['feedback_remaining_ge3']+=phase==1 and remaining>=3
    own_org=state['agents'][aid]['org']
    jobs_open_at_end=any(j['org']==own_org and j['created']<=period and (j['status']=='open' or j['completed_period']>period) for j in state['jobs'].values())
    groups[group]['remaining_ge2_and_open']+=remaining>=2 and jobs_open_at_end
  spent=sum(e['units'] for e in events if e['kind']=='effort_spent' and e['actor'] in focal)
  transfer_out=sum(e['units'] for e in events if e['kind']=='effort_allocated' and e['actor'] in focal)
  transfer_in=sum(e['units'] for e in events if e['kind']=='effort_received' and e['actor'] in focal)
  remaining=sum(e['remaining'] for e in close.values() if e['actor'] in focal)
  capacity=12*24*4+transfer_in-transfer_out
  assert capacity==spent-transfer_out+remaining
  results=[e for e in events if e['kind']=='service_result'];direct=[e for e in results if e['method']=='submit']
  knownref=[];noref=[]
  for e in direct:
   prev=next(p for p in reversed(plans) if p['actor']==e['actor'] and p['period']==e['round'] and p['event_id']<e['id'])
   obs=observations[(arm,e['round'],e['actor'],prev['phase'])];j=state['jobs'][e['job_id']]
   (knownref if j['kind']=='document_brief' or j['reference_id'] in obs['known_reference_ids'] else noref).append(e)
  row={'seed':block['seed'],'arm':arm,'capacity_with_boundary_transfers':capacity,'spent_nontransfer':spent-transfer_out,'remaining':remaining,'unused_fraction':remaining/capacity,'duty':sum(e['units'] for e in events if e['kind']=='effort_spent' and e['actor'] in focal and e['operation'].startswith('scheduled_')),'groups':{k:dict(v) for k,v in groups.items()},'planned_investment_operations':[{'key':list(k),'n':v} for k,v in bytype.items()],'all_closed_target_rejections':len(collisions),'exact_closed_submit_rejections':sum(x['reason']=='job already completed; choose from the current open queue' for x in collisions),'closed_target_visible_open':sum(x['visible_as_open_in_decision'] for x in collisions),'closed_target_same_period':sum(x['same_period_completion'] for x in collisions),'closed_target_feedback_remaining_ge3':sum(x['phase']==1 and x['period_end_effort']>=3 for x in collisions),'invalid_ai_submission':dict(invalidai),'direct_results':{'attempts':len(direct),'correct':sum(e['correct'] for e in direct),'with_reference_or_plain':{'attempts':len(knownref),'correct':sum(e['correct'] for e in knownref)},'missing_reference':{'attempts':len(noref),'correct':sum(e['correct'] for e in noref)}},'last_decisions_with_remaining_ge2_and_open':sum(x['remaining_ge2_and_open'] for k,x in groups.items() if k in ['nominee','other']),'observation':{'min_operations':min(len(o['operations']) for o in frames),'max_operations':max(len(o['operations']) for o in frames),'max_chars':max(len(json.dumps(o)) for o in frames),'trimmed_frames':sum(bool(o['omitted_for_context']) for o in frames),'has_terminal_horizon':any(any(k in o for k in ['horizon','remaining_periods','terminal_period']) for o in frames)},'backlog':sum(j['status']=='open' for j in state['jobs'].values()),
       'mentor_task_access': {a:len(state['agents'][a]['known_jobs']) for a in state['alumni']},
       'focal_external_voluntary_messages':sum(e['kind']=='message_sent' and e['message_kind']=='message' and ((e['actor'] in state['alumni']) != (e['target'] in state['alumni'])) for e in events),
       'accepted_share_job':sum(e['kind']=='action_result' and e['accepted'] and e['operation']=='share_job' for e in events)}
  rows.append(row);collision_examples+=collisions
out={'version':'0.10.0','as_of':'2026-10-13','scope':'Post hoc log and code analysis; no new model calls or treatment-effect estimate.','arms':rows,'focal_investment_term_matches':lexical,'closed_target_events':collision_examples,'method':'Explicit lexical matching is an exploratory retrieval aid, not a validated coding of latent motives. Reasons and project states are agent self-reports.','source_result':'research/live_autonomy_v10_2026-10-13.json'}
out['recurrence_audit']=recurrence;out['all_observation_trimming']=dict(all_obs)
focal_plans=[p for p in all_plans if p['focal']]
exact=[e for e in collision_examples if e['reason']=='job already completed; choose from the current open queue']
out['aggregate']={'focal_plan_records':len(focal_plans),'capacity_with_boundary_transfers':sum(r['capacity_with_boundary_transfers'] for r in rows),'unused_effort':sum(r['remaining'] for r in rows),'actor_periods':1728,'leftover_ge2_and_open':sum(r['last_decisions_with_remaining_ge2_and_open'] for r in rows),'feedback_used_remaining_ge3':sum(r['groups'][g]['feedback_remaining_ge3'] for r in rows for g in ['nominee','other']),'closed_submit_rejections':len(exact),'closed_submit_same_period':sum(e['same_period_completion'] for e in exact),'closed_submit_visible_open':sum(e['visible_as_open_in_decision'] for e in exact),'collision_feedback_ge3_unique_actor_periods':len({(e['seed'],e['arm'],e['period'],e['actor']) for e in exact if e['phase']==1 and e['period_end_effort']>=3}),'I_nominee_initial_decisions_ready_with_ge2_effort':sum(p['arm']=='I' and p['nominee'] and p['phase']==0 and p['sandbox_ready'] and p['effort_at_decision']>=2 for p in focal_plans),'narrow_term_counts':{w:sum(bool(re.search(r'\b'+w+r'\b',' '.join([p['brief_reason'],p['memory_note'],*p['project_state'].values()]),re.I)) for p in focal_plans) for w in ['python','automation','automate','script','develop','investment','build','reusable']}}
(R/'research/v10_investment_analysis_2026-10-13.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
(R/'runs/v10_investment_plan_contexts.json').write_text(json.dumps(all_plans,ensure_ascii=False)+'\n')
for r in rows:
 print(json.dumps({k:r[k] for k in ['seed','arm','unused_fraction','groups','direct_results','all_closed_target_rejections','closed_target_visible_open','closed_target_feedback_remaining_ge3','invalid_ai_submission','observation']},ensure_ascii=False))
print('FOCAL_TERM_MATCHES',len(lexical))
