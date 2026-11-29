"""Retrospective code assays and exact-replay state witnesses; zero new model calls."""
from copy import deepcopy
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.autonomy_v11 import Society
from ai_champ_mas.autonomy_v10_data import score
from ai_champ_mas.provider import ReplayClient,digest,save_json

def read(p):return json.loads(Path(p).read_text())
def step(op,**kw):return {'operation':op,'target':None,'project_id':None,'artifact_ids':[],'content':'','artifact_kind':None,'scope':None,'description':'','knowledge_sources':[],'work_id':None,'draft_operation':None,'effort_units':'0',**kw}
def plan(st,follow=True):return {'project_state':{k:'' for k in ['problem','objective','working_hypothesis','next_checkpoint','collaboration_needs']},'plan':[st],'brief_reason':'Scripted technical-feasibility check, not an LLM choice.','memory_note':'','request_followup':follow,'improvement_update':None,'scheduled_contribution':{'choice':'none','content':'','artifact_ids':[]}}
def clone(snapshot):
    w=Society(snapshot['config']);w.__dict__=deepcopy(snapshot);return w

class Capture(ReplayClient):
    def __init__(self,path,targets):super().__init__(path);self.targets=targets;self.captures={};self.world=None
    def complete_many(self,requests):
        m=requests[0][3];key=(m['arm'],m['round'],m['phase'])
        if key in self.targets:
            self.captures[key]={'state':self.world.snapshot(),'observations':{r[3]['actor']:deepcopy(r[1]) for r in requests}}
        return [self.complete(*r) for r in requests]

def main():
    analysis=read(ROOT/'research/v11_recipient_nonuse_2026-10-13.json')
    source=ROOT/'runs/autonomy-v11-seed202';manifest=read(source/'manifest.json');c=manifest['config']
    assert all(r['seed']==202 for r in analysis['recipients'])
    targets={(r['arm'],r['first_receipt_world_period'],0) for r in analysis['recipients']}|{('I',24,0)}
    client=Capture(source/'calls.jsonl',targets)
    w=Society(c)
    for _ in range(2):client.world=w;w.step(client,'shared')
    assert digest(w.snapshot())==manifest['branch_point_hash']
    worlds={a:w.branch(a=='I') for a in ['N','I']}
    for i in range(24):
        for arm in (['N','I'] if (i+c['seed'])%2==0 else ['I','N']):
            client.world=worlds[arm];worlds[arm].step(client,arm)
    assert client.calls==len(client.records)==1796
    assert {a:digest(w.snapshot()) for a,w in worlds.items()}==manifest['final_state_hashes']
    results=[]
    for r in analysis['recipients']:
        arm,aid,key=r['arm'],r['actor'],r['artifact_id'];state=worlds[arm].snapshot();w=clone(state)
        captured=client.captures[(arm,r['first_receipt_world_period'],0)];guard=clone(captured['state']);before=guard.agents[aid]['effort']
        error=None
        try:guard.apply(aid,step('prepare_artifact',target=key),captured['observations'][aid],{'created':[],'used_ai':False},None,'offline_probe')
        except ValueError as exc:error=str(exc)
        guard_result={'accepted':error is None,'error':error,'effort_before':before,'effort_after':guard.agents[aid]['effort']}
        trials=[]
        for candidate in r['candidate_matching_jobs']:
            job=state['jobs'][candidate['job_id']]
            base={**deepcopy(job['payload']),'dictionary':deepcopy(state['references'][job['reference_id']])}
            output=w.execute(key,base,{key})
            result={'candidate':candidate,'with_matching_reference':{'runtime_ok':output['ok'],'error':output.get('error'),'grade':score(job,output.get('value'))}}
            if not candidate['reference_known']:
                unavailable=w.execute(key,{**base,'dictionary':None},{key})
                result['without_unacquired_reference']={'runtime_ok':unavailable['ok'],'error':unavailable.get('error'),'grade':score(job,unavailable.get('value'))}
            trials.append(result)
        results.append({'seed':202,'arm':arm,'actor':aid,'artifact_id':key,'capture_state_hash':digest(captured['state']),
            'prepare_at_first_receipt_guard':guard_result,'retrospective_compatible_job_trials':trials,
            'trial_totals':{'unique_visible_matching_jobs':len(trials),'correct_with_matching_reference':sum(t['with_matching_reference']['grade']['correct'] for t in trials),
                'reference_already_known_at_first_visibility':sum(t['candidate']['reference_known'] for t in trials),
                'source_already_inspected_at_first_visibility':sum(t['candidate']['already_inspected'] for t in trials)}})
    cap=client.captures[('I',24,0)];aid='org2-s1';key='artifact-0db8c5872ac9eb6a-mentor-0'
    w=clone(cap['state']);obs=cap['observations'][aid]
    # Predetermined choice: lexically first observed/inspected, open, unclaimed
    # matching-family job with its reference already present. No oracle selection.
    candidates=sorted(p['id'] for p in obs['inspected_payloads'] if w.jobs[p['id']]['kind']=='version_lookup' and p['status']=='open' and p.get('claim') in [None,aid] and p.get('dictionary'))
    target=candidates[0];before=len(w.events)
    route=[step('prepare_artifact',target=key),step('test_artifact',target=key,content=target),step('run_artifact',target=target,artifact_ids=[key])]
    for phase,st in enumerate(route):
        w.phase=phase;w.decision_counts[aid]=phase
        o=obs if phase==0 else w.observe(aid)
        w.decision_counts[aid]+=1;w.apply_plan(aid,plan(st,phase<2),o,None,'offline_feasibility')
    events=w.events[before:]
    assert not [e for e in events if e['kind']=='action_result' and not e['accepted']]
    test=next(e for e in events if e['kind']=='artifact_tested');result=next(e for e in events if e['kind']=='service_result')
    assert all(x['passed'] for x in test['results']) and result['correct']
    effort=sum(e['units'] for e in events if e['kind']=='effort_spent');assert effort==3 and w.agents[aid]['effort']==1
    witness={'kind':'scripted_state_witness_not_observed_agent_behavior','arm':'I','actor':aid,'world_period':24,'phase_start':0,
        'capture_state_hash':digest(cap['state']),'job_id':target,'job_created':w.jobs[target]['created'],'job_deadline':w.jobs[target]['deadline'],
        'steps':route,'effort_spent':effort,'effort_remaining':w.agents[aid]['effort'],'cognitive_actions':len(route),'execution_slots_remaining':w.execution_slots['org2'],
        'test_passes':sum(x['passed'] for x in test['results']),'test_cases':len(test['results']),'correct':result['correct'],'on_time':result['on_time'],
        'assumptions':['Other actors are held fixed during these three diagnostic actions.','Uses an already-inspected old backlog case with acquired referencev0 and a contextual test, not the current-v3 family test.','The case is overdue: this proves rule-level feasibility, not timely-service improvement or optimality.','No model is asked to choose this path; no original world state or outcome is updated.'],
        'events':events}
    assert all(digest((ROOT/p).read_text())==h for p,h in read(ROOT/'research/v11_frozen_protocol_2026-10-13.json')['source_hashes'].items())
    for p,h in analysis['source_hashes'].items():
        assert (digest(read(ROOT/p)) if p.endswith('checkpoint.json') else digest((ROOT/p).read_text()))==h
    out={'api_calls':0,'kind':'post_hoc_code_and_constraint_diagnostics','exact_replay_responses':client.calls,'exact_final_states_match':True,
         'selection':'All distinct matching-family jobs visible in any post-receipt decision of each of the four recipients; no success-based filtering.',
         'important_limit':'Assays supply actual case inputs and matching references. Some inputs/references were not yet acquired by the actor. Assay passes are not observed adoption, and do not prove general quality outside these cases.',
         'recipient_trials':results,'feasibility_witness':witness,'original_sources_unchanged':True}
    save_json(ROOT/'research/v11_recipient_nonuse_feasibility_2026-10-13.json',out)
    for r in results:print(r['arm'],r['actor'],r['prepare_at_first_receipt_guard'],r['trial_totals'])
    print('witness',{k:witness[k] for k in ['job_id','effort_spent','effort_remaining','correct','on_time']})
if __name__=='__main__':main()
