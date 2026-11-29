from copy import deepcopy
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.autonomy_v10 import Society
from ai_champ_mas.provider import digest
R=ROOT
source=R/'runs/autonomy-v10-seed101/branch_point.json'; before=source.read_bytes();prefix=json.loads(before)
probe=R/'runs/autonomy-v10-probe-initial/calls.jsonl'
# Predeclared lexically first passing development response from the existing diagnostic.
summary=json.loads((probe.parent/'summary.json').read_text())
author=sorted(r['actor'] for r in summary['rows'] if r['domain']=='development' and r['passed_all'])[0]
code=next(r['parsed']['content'] for line in probe.open() if 'parsed' in (r:=json.loads(line)) and r['metadata']['actor']==author and r['metadata']['domain']=='development')
def step(op,**kw): return {'operation':op,'target':None,'project_id':None,'artifact_ids':[],'content':'','artifact_kind':None,'scope':None,'description':'','knowledge_sources':[],'work_id':None,'draft_operation':None,'effort_units':'0',**kw}
def plan(actions,follow=False):return {'project_state':{k:'' for k in ['problem','objective','working_hypothesis','next_checkpoint','collaboration_needs']},'plan':actions,'brief_reason':'Scripted cost/permission feasibility check, not an LLM decision or new society observation.','memory_note':'','request_followup':follow,'scheduled_contribution':{'choice':'none','content':'','artifact_ids':[]}}
def run(route):
 w=Society(prefix['config']);w.__dict__=deepcopy(prefix);w=w.branch(False);aid='org0-s0';key=None
 assert 'ref-org0-v0' in w.agents[aid]['reference_ids']
 for period in range(2,11):
  w.begin_round(); assert w.round==period
  if route=='python' and period==2:
   p=plan([step('request_sandbox'),step('write_artifact',artifact_kind='python',description='Diagnostic-derived parameterized register parser; offline feasibility witness',content=code),step('prepare_artifact',target='$last_artifact')]);w.apply_plan(aid,p,w.observe(aid),None,'offline_feasibility')
   key=next(k for k,a in w.artifacts.items() if a['kind']=='python')
  elif route=='python' and period==3:
   w.apply_plan(aid,plan([step('test_artifact',target=key,content='document_register')]),w.observe(aid),None,'offline_feasibility')
  elif period==8:
   w.apply_plan(aid,plan([step('read_reference',target='ref-org0-v1')]),w.observe(aid),None,'offline_feasibility')
  jobs=[]
  if route=='python' and period in [4,9]:jobs=[f'job-org0-{(4 if period==4 else 8):03}',f'job-org0-{(4 if period==4 else 8):03}-extra1']
  elif route=='manual' and period in [4,5,9,10]:jobs=[f'job-org0-{(4 if period<8 else 8):03}'+('-extra1' if period in [5,10] else '')]
  if jobs:
   w.apply_plan(aid,plan([step('inspect',target=j) for j in jobs],True),w.observe(aid),None,'offline_feasibility')
   w.phase=1
   # The manual route is an explicitly oracle-correct accounting baseline;
   # it does not claim that a freely acting model would choose or attain it.
   actions=[step('run_artifact',target=j,artifact_ids=[key]) if route=='python' else step('submit',target=j,content=json.dumps({'answers':w.jobs[j]['expected']})) for j in jobs]
   w.apply_plan(aid,plan(actions),w.observe(aid),None,'offline_feasibility')
  w.end_round()
 events=[e for e in w.events if e['round']>=2 and e['actor']==aid]
 successes=[e for e in events if e['kind']=='service_result' and e['correct']]
 assert len(successes)==4 and all(e['on_time'] for e in successes)
 assert not [e for e in events if e['kind']=='action_result' and not e['accepted']]
 return {'route':route,'effort':sum(e['units'] for e in events if e['kind']=='effort_spent'),'correct':len(successes),'on_time':sum(e['on_time'] for e in successes),'completed_jobs':[e['job_id'] for e in successes],'costs':[e for e in events if e['kind']=='effort_spent'],'test_results':[e for e in events if e['kind']=='artifact_tested']}
rows=[run('manual'),run('python')];assert rows[0]['completed_jobs']==rows[1]['completed_jobs'];assert source.read_bytes()==before
out={'kind':'scripted_feasibility_witness_not_LLM_experiment','source_state':str(source),'source_hash':digest(prefix),'diagnostic_code_source':str(probe),'code_author':author,'selection':'lexically first passing development response','actor':'org0-s0','assumptions':['No competing actors act in the cloned window.','Actor already knows referencev0; both paths independently obtain referencev1.','Coding and test results are actually executed in the existing OS sandbox.','Manual outputs are oracle-correct for cost accounting, not predicted behavior.','No deployment, publication or collaboration required.','At most two observation/plan phases per period; all effort and execution-slot checks remain active.'],'paths':rows,'conclusion':'A functioning private Python route exists at15effort versus18for four oracle-correct direct jobs, including common reference reading. This refutes technical impossibility, not a causal explanation for actual choices.','api_calls':0,'saved_society_state_unchanged':True}
(R/'research/v10_investment_feasibility_2026-10-13.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print({r['route']:{k:r[k] for k in ['effort','correct','on_time']} for r in rows})
