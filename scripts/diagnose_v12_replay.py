"""Offline diagnosis only. No changes to frozen sources, responses or live outcomes."""
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import socket
import sys
import time
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.autonomy_v12 import Society
from ai_champ_mas.provider import ReplayClient,ProviderError,OpenAIClient,canonical,digest,save_json,append_json
from ai_champ_mas.schema import validate

LABELS=['A-seed4102','C-seed4102','B-seed4103','E-seed4102']
OUT=ROOT/'runs/v12-replay-diagnosis-2026-10-18'
REPORT=ROOT/'research/v12_replay_diagnosis_2026-10-18.json'
ORIGINAL_EXECUTE=Society.execute


def read(path):return json.loads(Path(path).read_text())

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()


def diff(a,b,path='$',limit=60):
    result=[]
    def walk(x,y,p):
        if len(result)>=limit:return
        if type(x)!=type(y):result.append({'path':p,'recorded':x,'reconstructed':y});return
        if isinstance(x,dict):
            for k in sorted(set(x)|set(y)):
                if k not in x or k not in y:result.append({'path':p+'.'+k,'recorded':x.get(k,'<absent>'),'reconstructed':y.get(k,'<absent>')})
                else:walk(x[k],y[k],p+'.'+k)
                if len(result)>=limit:return
        elif isinstance(x,list):
            if len(x)!=len(y):result.append({'path':p+'.length','recorded':len(x),'reconstructed':len(y)})
            for n,(u,v) in enumerate(zip(x,y)):walk(u,v,p+f'[{n}]')
        elif x!=y:result.append({'path':p,'recorded':x,'reconstructed':y})
    walk(a,b,path)
    return result


def successful_records(path):
    with Path(path).open() as f:
        for line in f:
            row=json.loads(line)
            if row.get('record_type')=='result' and 'parsed' in row:yield row


def first_difference(live,replayed):
    n=next((n for n,(a,b) in enumerate(zip(live,replayed)) if a!=b),None)
    if n is None:return {'exact_event_prefix':len(replayed),'live_event_count':len(live)}
    plan=next((e for e in reversed(live[:n]) if e['kind']=='plan'),None)
    return {'event_index':n,'exact_event_prefix':n,'live_event':live[n],'old_replay_event':replayed[n],
            'preceding_plan':{'id':plan['id'],'actor':plan['actor'],'round':plan['round'],'phase':plan['phase'],
                              'proposal':plan['proposal']} if plan else None,
            'event_differences':diff(live[n],replayed[n])}


def timeout_map(events):
    result={};plan=None
    for e in events:
        if e['kind']=='plan':plan=e
        if e['kind']=='code_execution' and e['result'].get('error')=='execution_timeout':
            if e.get('service_id') or not plan or plan['round']!=e['round']:raise ValueError('Unmapped background timeout')
            result[(plan['id'],e['artifact_id'],0)]={'event_id':e['id'],'round':e['round'],'actor':e['actor'],'result':e['result']}
        if e['kind']=='artifact_tested':
            for n,t in enumerate(e['results']):
                if t.get('error')=='execution_timeout':
                    if not plan or plan['round']!=e['round']:raise ValueError('Unmapped test timeout')
                    result[(plan['id'],e['artifact_id'],n)]={'event_id':e['id'],'round':e['round'],'actor':e['actor'],
                        'result':{'ok':False,'error':'execution_timeout','executed':[]},'test_index':n}
    return result


class DiagnosticReplay(ReplayClient):
    def __init__(self,records):
        self.records=records;self.calls=0;self.usage={'input_tokens':0,'output_tokens':0};self.mismatch=None
    def complete(self,system,observation,schema,metadata):
        if self.calls>=len(self.records):raise ProviderError('Replay exhausted')
        record=self.records[self.calls]
        original=record['request'];expected=json.loads(original['input'][1]['content'])
        matches={'metadata':record['metadata']==metadata,'system':original['input'][0]['content']==system,
                 'schema':original['text']['format']['schema']==schema,
                 'observation':original['input'][1]['content']==canonical(observation)}
        if not all(matches.values()):
            self.mismatch={'suffix_request_ordinal':self.calls+1,'original_attempt':record['call'],
                'recorded_metadata':record['metadata'],'reconstructed_metadata':metadata,'matches':matches,
                'observation_differences':diff(expected,observation),
                'recorded_observation_hash':digest(expected),'reconstructed_observation_hash':digest(observation)}
        return super().complete(system,observation,schema,metadata)


def execute_suffix(label,arm,mode,records,state,timeouts,live_final):
    world=Society.__new__(Society);world.__dict__=deepcopy(state)
    selected=[r for r in records if r['metadata']['arm']==arm and r['metadata']['round']>world.round]
    client=DiagnosticReplay(selected);counts=Counter();invocations=[];injected=[]
    path=OUT/f'{label}-{arm}-{mode}-tool-invocations.jsonl'
    if path.exists():raise ValueError('Diagnostic output exists; refusing overwrite')
    path.touch()
    def execute_tool(w,entry,cases_payload,allowed):
        plan=next((e for e in reversed(w.events) if e['kind']=='plan' and e['round']==w.round),None)
        pid=plan['id'] if plan else None
        index=counts[(pid,entry)];counts[(pid,entry)]+=1
        key=(pid,entry,index)
        codes=w.artifact_codes(entry,allowed)
        data={'entry':entry,'codes':codes,'payload':cases_payload}
        began=time.monotonic()
        if mode=='recorded_timeout_control' and key in timeouts:
            result=deepcopy(timeouts[key]['result']);injected.append({'key':list(key),**timeouts[key]})
        else:result=ORIGINAL_EXECUTE(w,entry,cases_payload,allowed)
        item={'round':w.round,'phase':w.phase,'actor':plan['actor'] if plan else None,
              'plan_id':pid,'artifact_id':entry,'invocation_index':index,'input_hash':digest(data),
              'code_hashes':{k:digest(v) for k,v in codes.items()},'payload_hash':digest(cases_payload),
              'seconds_observed_in_diagnostic':time.monotonic()-began,'substituted_recorded_timeout':mode=='recorded_timeout_control' and key in timeouts,
              'result':result}
        invocations.append(item);append_json(path,{**item,'input':data})
        return result
    error=None
    with patch.object(Society,'execute',execute_tool), \
         patch.object(OpenAIClient,'complete',side_effect=AssertionError('No new model call allowed')) as forbidden, \
         patch.object(socket.socket,'connect',side_effect=AssertionError('No network allowed')):
        try:
            for _ in range(world.round+1,live_final['round']+1):world.step(client,arm)
        except ProviderError as e:error=str(e)
        api_attempts=forbidden.call_count
    final_hash=digest(world.snapshot());live_hash=digest(live_final)
    event_diff=first_difference(live_final['events'],world.events)
    result={'mode':mode,'arm':arm,'checkpoint_start_round':state['round'],'ended_round':world.round,
        'error':error,'stored_responses_consumed':client.calls,'available_suffix_responses':len(selected),
        'first_request_mismatch':client.mismatch,'event_comparison':event_diff,
        'final_state_hash':final_hash,'original_final_state_hash':live_hash,'final_state_matches':final_hash==live_hash,
        'all_suffix_requests_match':client.mismatch is None and client.calls==len(selected),
        'injected_recorded_timeouts':injected,'tool_invocations':invocations,'new_api_calls':api_attempts}
    save_json(OUT/f'{label}-{arm}-{mode}.json',result)
    return result


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    frozen=read(ROOT/'research/v12_frozen_protocol_2026-10-14.json')
    for p,h in {**frozen['source_hashes'],**frozen['script_hashes']}.items():assert digest((ROOT/p).read_text())==h,p
    paths=[]
    for label in LABELS:
        live=ROOT/f'runs/autonomy-v12-{label}';replayed=Path(str(live)+'-replay')
        paths += [live/'manifest.json',live/'calls.jsonl',replayed/'manifest.json']
        for arm in ['N','I']:
            paths += [live/arm/'checkpoint.json',live/arm/'checkpoint-24.json',replayed/f'incomplete-{arm}.json',replayed/arm/'checkpoint.json']
    print('Hashing original evidence before analysis',flush=True)
    hashes={str(p.relative_to(ROOT)):sha(p) for p in paths}
    save_json(OUT/'original_file_hashes_before.json',hashes)
    report={'status':'diagnosis_running','created_at_utc':datetime.now(timezone.utc).isoformat(),
        'scope':'Read-only investigation; original model rules, API responses and observed outcomes are immutable.',
        'controlled_experiment':'Separate cloned checkpoint24 states. Fresh-runtime replay versus substituting ONLY observed live execution_timeout returns. The substitution is an offline diagnostic control, not a live-model fix or counterfactual result.',
        'new_api_calls':0,'cases':[],'source_preservation_before':hashes,'python':sys.version,'python_executable':sys.executable}
    for label in LABELS:
        print(label,'reading evidence',flush=True)
        folder=ROOT/f'runs/autonomy-v12-{label}';old=Path(str(folder)+'-replay')
        manifest=read(folder/'manifest.json');old_manifest=read(old/'manifest.json')
        records=list(successful_records(folder/'calls.jsonl'))
        expected=records[old_manifest['calls']-1]
        finals={a:read(folder/a/'checkpoint.json') for a in ['N','I']}
        old_states={a:read(old/f'incomplete-{a}.json') for a in ['N','I']}
        differences={a:first_difference(finals[a]['events'],old_states[a]['events']) for a in ['N','I']}
        affected=[a for a in ['N','I'] if 'event_index' in differences[a]]
        assert len(affected)==1
        case={'label':label,'old_failure_request_ordinal':old_manifest['calls'],
              'old_failure_request_attempt':expected['call'],'old_failure_request_metadata':expected['metadata'],
              'old_event_comparisons':differences,'affected_arm':affected[0],
              'frozen_config_matches':manifest['config'] in frozen['configurations'],
              'live_provenance_matches':manifest['provenance']['source_hashes']==frozen['source_hashes'],
              'old_replay_provenance_matches':old_manifest['provenance']['source_hashes']==frozen['source_hashes'],
              'live_and_replay_configs_identical':manifest['config']==old_manifest['config'],
              'logical_requests_unique':len({canonical(r['metadata']) for r in records})==len(records),
              'recorded_timeouts':{},'diagnostic_controls':{}}
        for arm in ['N','I']:
            t=timeout_map(finals[arm]['events']);case['recorded_timeouts'][arm]=[{'key':list(k),**v} for k,v in t.items()]
        arm=affected[0];start=read(folder/arm/'checkpoint-24.json')
        print(label,arm,'fresh-runtime diagnostic',flush=True)
        case['fresh_runtime_diagnostic']=execute_suffix(label,arm,'fresh_runtime',records,start,timeout_map(finals[arm]['events']),finals[arm])
        for arm in ['N','I']:
            start=read(folder/arm/'checkpoint-24.json')
            print(label,arm,'recorded-timeout diagnostic control',flush=True)
            case['diagnostic_controls'][arm]=execute_suffix(label,arm,'recorded_timeout_control',records,start,timeout_map(finals[arm]['events']),finals[arm])
        report['cases'].append(case);save_json(REPORT,report)
        del records,finals,old_states
    print('Verifying originals after all diagnostic runs',flush=True)
    after={str(p.relative_to(ROOT)):sha(p) for p in paths}
    assert hashes==after,'Original evidence changed'
    for p,h in {**frozen['source_hashes'],**frozen['script_hashes']}.items():assert digest((ROOT/p).read_text())==h,p
    report.update(status='offline_diagnosis_complete',original_evidence_unchanged=True,frozen_sources_unchanged=True,
        diagnostic_control_exact_final_states=sum(r['final_state_matches'] and r['all_suffix_requests_match'] for c in report['cases'] for r in c['diagnostic_controls'].values()),
        total_injected_recorded_timeouts=sum(len(r['injected_recorded_timeouts']) for c in report['cases'] for r in c['diagnostic_controls'].values()),
        finished_at_utc=datetime.now(timezone.utc).isoformat(),
        limits=['Host CPU, filesystem/icloud latency and scheduling were not separately instrumented in the live sandbox; the exact upstream reason for each 5-second timeout cannot be identified from these logs.',
                'Tool input/result hashes and elapsed sandbox timings were not stored on every live test invocation. Diagnostic input hashes are reconstructed evidence, not retroactively measured live telemetry.',
                'Restoring recorded timeout returns demonstrates a replay cause; it neither removes live failures nor proves that live outcome differences represent real public-sector mechanisms.',
                'The full original replay validations remain failed; these separately labelled checkpoint24 controls are not substituted into original manifests or approved as repaired production validation.'])
    save_json(REPORT,report)
    print(json.dumps({'status':report['status'],'exact_control_states':report['diagnostic_control_exact_final_states'],'timeouts':report['total_injected_recorded_timeouts'],'new_api_calls':0}),flush=True)

if __name__=='__main__':main()
