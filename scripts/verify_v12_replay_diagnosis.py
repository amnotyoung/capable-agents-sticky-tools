"""Independent checks and fixed-input sandbox probes; never calls a model."""
from collections import Counter
from datetime import datetime,timezone
import json
from pathlib import Path
import socket
import sqlite3
import sys
import time
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import digest,save_json,OpenAIClient
from ai_champ_mas.autonomy_v12 import Society
from ai_champ_mas.autonomy_v10_data import score
from ai_champ_mas.sandbox import execute_python
from diagnose_v12_replay import read,sha,successful_records


def budget_snapshot():
    con=sqlite3.connect('file:'+str(ROOT/'runs/v12-budget.sqlite')+'?mode=ro',uri=True)
    result=con.execute('SELECT COUNT(*),SUM(bound) FROM charges').fetchone();con.close()
    return list(result)


def main():
    report=read(ROOT/'research/v12_replay_diagnosis_2026-10-18.json');assert report['status']=='offline_diagnosis_complete'
    budget_before=budget_snapshot();prefix_checks=[];probes=[];record_integrity=[]
    with patch.object(OpenAIClient,'complete',side_effect=AssertionError('No API allowed')) as forbidden, \
         patch.object(socket.socket,'connect',side_effect=AssertionError('No network allowed')):
        for case in report['cases']:
            label=case['label'];folder=ROOT/f'runs/autonomy-v12-{label}';old=Path(str(folder)+'-replay')
            print(label,'verifying prefix, records and timeout probes',flush=True)
            m=read(folder/'manifest.json')
            first=case['fresh_runtime_diagnostic']['first_request_mismatch']
            assert first['original_attempt']==case['old_failure_request_attempt']
            assert first['matches']=={'metadata':True,'system':True,'schema':True,'observation':False}
            count=0
            for r in successful_records(folder/'calls.jsonl'):
                assert r['request_hash']==digest(r['request'])
                assert json.loads(r['output_text'])==r['parsed']
                count+=1
            record_integrity.append({'pair':label,'successful_responses_checked':count,'request_hashes_and_response_parsing_valid':True})
            for arm in ['N','I']:
                live_prefix=read(folder/arm/'checkpoint-24.json');old_prefix=read(old/arm/'checkpoint-24.json')
                assert digest(live_prefix)==digest(old_prefix)
                prefix_checks.append({'pair':label,'arm':arm,'entire_checkpoint24_matches_original_failed_replay':True,'state_hash':digest(live_prefix)})
                control=case['diagnostic_controls'][arm]
                assert control['all_suffix_requests_match'] and control['final_state_matches']
                assert control['final_state_hash']==m['final_state_hashes'][arm]
                state=read(folder/arm/'checkpoint.json');w=Society.__new__(Society);w.__dict__=state
                events={e['id']:e for e in state['events']}
                wanted={tuple(t['key']):t for t in case['recorded_timeouts'][arm]}
                trace=ROOT/f'runs/v12-replay-diagnosis-2026-10-18/{label}-{arm}-recorded_timeout_control-tool-invocations.jsonl'
                for line in trace.read_text().splitlines():
                    item=json.loads(line)
                    if not item['substituted_recorded_timeout']:continue
                    key=(item['plan_id'],item['artifact_id'],item['invocation_index']);saved=wanted[key];e=events[saved['event_id']]
                    data=item['input'];assert digest(data)==item['input_hash']
                    if e['kind']=='code_execution':job=state['jobs'][e['job_id']]
                    else:
                        index=saved['test_index'];test=e['results'][index]
                        context=state['jobs'][e['source_case']] if e.get('source_case') else None
                        period=context['created'] if context else e['round']
                        org=context['org'] if context else state['agents'][e['actor']]['org']
                        job=w.make_job(period,org,60+index%2,True,test['family'])
                    assert {k:v for k,v in data['payload'].items() if k!='dictionary'}==job['payload']
                    dictionary=data['payload']['dictionary']
                    assert dictionary is None or dictionary==state['references'][job['reference_id']]
                    start=time.monotonic();actual=execute_python(data['entry'],data['codes'],data['payload']);seconds=time.monotonic()-start
                    grading=score(job,actual.get('value')) if actual['ok'] else None
                    probes.append({'pair':label,'arm':arm,'live_event_id':e['id'],'live_round':e['round'],
                        'test_index':saved.get('test_index'),'plan_id':key[0],'artifact_id':key[1],'input_hash':item['input_hash'],
                        'live_error':'execution_timeout','unchanged_five_second_runtime_result':actual,
                        'independent_grading':grading,'diagnostic_seconds':seconds,
                        'input_reconstruction_matches_original_job_or_test_context':True,
                        'interpretation':'Isolated code capability probe; not a replacement live outcome or a new agent decision.'})
        api_calls=forbidden.call_count
    assert api_calls==0
    for p,h in report['source_preservation_before'].items():assert sha(ROOT/p)==h,p
    frozen=read(ROOT/'research/v12_frozen_protocol_2026-10-14.json')
    for p,h in {**frozen['source_hashes'],**frozen['script_hashes']}.items():assert digest((ROOT/p).read_text())==h,p
    budget_after=budget_snapshot();assert budget_before==budget_after
    result={'status':'verified','checked_at_kst':datetime.now(timezone.utc).astimezone(timezone(__import__('datetime').timedelta(hours=9))).isoformat(),
        'new_api_calls':api_calls,'budget_ledger_unchanged':True,'budget_snapshot':budget_after,
        'original_evidence_unchanged':True,'frozen_model_sources_unchanged':True,
        'prefix_checks':prefix_checks,'record_integrity':record_integrity,'sandbox_probes':probes,
        'probe_count':len(probes),'probes_without_timeout':sum(p['unchanged_five_second_runtime_result']['ok'] for p in probes),
        'independently_correct_probes':sum(bool(p['independent_grading'] and p['independent_grading']['correct']) for p in probes),
        'control_final_states_matching_manifest':8,'diagnostic_observation_mismatches_reproduced_at_identical_requests':4,
        'note':'No live outcomes, original replay statuses, prompts, rules or saved model outputs were changed. No original failed replay is reclassified as passed by this report.'}
    save_json(ROOT/'research/v12_replay_diagnosis_validation_2026-10-18.json',result)
    print(json.dumps({k:result[k] for k in ['status','new_api_calls','probe_count','probes_without_timeout','independently_correct_probes']}),flush=True)

if __name__=='__main__':main()
