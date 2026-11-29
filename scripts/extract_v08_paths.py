"""Extract all observed cross-organization reuse, service and revision paths in v0.8."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
paths={'date':'2026-10-12','selection':'All cross-organization verified reuse, all service lifecycles, and all revision events across the three frozen blocks; not selected by effect direction.',
       'cross_organization_reuse':[],'services':[],'revisions':[],
       'limits':['Assigned lecture attendance/delivery is institutional provision; lecturer-authored code attachment and later preparation/use are distinct choices.','A recorded path does not identify its contribution to the full I-minus-N outcome difference.','A final-period maintenance action has no observed subsequent operational window.']}
for seed in [101,202,303]:
 for arm in ['N','I']:
  state=json.loads((ROOT/f'runs/autonomy-v08-seed{seed}/{arm}/checkpoint.json').read_text());es=state['events']
  for e in es:
   if e['round']<state['post_start']:continue
   if e['kind']=='service_result' and e['correct'] and e['method']=='run_artifact' and any(state['agents'][x]['org']!=state['agents'][e['actor']]['org'] for x in e['contributors']):
    receiver=e['actor'];keys=e['executed_artifacts'];history=[]
    for h in es:
     if h['round']>e['round']:continue
     if h['kind']=='message_received' and h['actor']==receiver and any(k in h.get('artifact_ids',[]) for k in keys) or h['kind'] in ['artifact_requested','artifact_prepared','artifact_tested'] and h['actor']==receiver and h.get('artifact_id') in keys:
      history.append({k:v for k,v in h.items() if k not in ['text','output','content']})
    paths['cross_organization_reuse'].append({'seed':seed,'arm':arm,'use':e,'receiver_is_nominee':receiver in state['nominees'],
      'authors':[{k:state['agents'][a][k] for k in ['id','org','role','prior_certification_year']} for a in e['contributors']],
      'acquisition_preparation_and_test_history':history})
   if e['kind']=='artifact_revised':paths['revisions'].append({'seed':seed,'arm':arm,**e})
  for sid,service in state['services'].items():
   timeline=[e for e in es if e.get('service_id')==sid and e['kind'] in ['service_proposed','service_reviewed','service_maintained','service_paused','service_withdrawn','service_revision_staged','service_revision_reviewed','service_version_deployed','service_result']]
   paths['services'].append({'seed':seed,'arm':arm,'service':service,'timeline':timeline,
       'owner_role':state['agents'][service['owner']]['role'],
       'self_approval_present':any(e['kind']=='service_reviewed' and e['decision']=='approve' and e['actor']==service['owner'] for e in timeline)})
p=ROOT/'research/v08_dynamics_paths_2026-10-12.json';p.write_text(json.dumps(paths,ensure_ascii=False,indent=2)+'\n');print(p)
