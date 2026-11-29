"""Read-only trace audit and deterministic affordance probes; no LLM/API calls.

Probes prescribe actions only to test interfaces and cost accounting. They are not
new behavioral observations, interventions, or estimates of agent choices.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.autonomy_v07 import Society
from ai_champ_mas.runner import load_config,provenance
from ai_champ_mas.provider import save_json

DOC='''import json
def solve(p):
    d=p['dictionary']; f=d['fields']; latest={}
    for name,text in p['files'].items():
        if not name.endswith('.jsonl'): continue
        for line in text.splitlines():
            r=json.loads(line); key=r[f['ref']]
            if r[f['status']]==d['status_codes']['approved'] and int(r[f['version']])>int(latest.get(key,{}).get(f['version'],-1)):
                latest[key]=r
    return {'answers':{k:str(r[f['office']])+'|'+str(r[f['amount']]) for k,r in latest.items()}}
'''


def step(op,**kw):
    return dict(operation=op,target=None,project_id=None,artifact_ids=[],content='',
                artifact_kind=None,scope=None,description='',knowledge_sources=[],**kw) if not kw else {
                **step(op),**kw}


def act(w,aid,op,**kw):
    local={'created':[],'used_ai':False,'$ai_content':None}
    w.apply(aid,step(op,**kw),w.observe(aid),local,None,'offline-mechanics-probe')
    return local


def world():
    return Society(load_config(ROOT/'configs/autonomy_v07_seed101.json'))


def probes():
    out={}
    w=world();w.begin_round();owner='org0-s0';peer='org0-s1'
    key=act(w,owner,'write_artifact',artifact_kind='python',content=DOC,
            description='zzlookupdescriptiononly utility')['$last_artifact']
    act(w,owner,'publish',target=key,scope='organization');w.begin_round()
    assert key in [a['id'] for a in w.observe(peer)['organization_artifacts']]
    act(w,peer,'search',content='zzlookupdescriptiononly')
    description_found=[a['id'] for a in w.events[-1]['results']]
    act(w,peer,'search',content='answers')
    content_found=[a['id'] for a in w.events[-1]['results']]
    assert key not in description_found and key in content_found
    out['search_description_mismatch']={'description_visible_in_catalogue':True,
      'description_query_results':description_found,'code_query_finds_same_artifact':True,
      'diagnosis':'Search does not index the displayed author_description. No actual run used search, so this is not an identified cause of the recorded null result.'}

    w=world();w.begin_round();ids=[]
    for i in range(4):
        if i==2:w.begin_round()
        ids.append(act(w,owner,'write_artifact',artifact_kind='python',content=DOC+f'\n# numbered fixture\nPROBE={i}\n',description='Context recency probe')['$last_artifact'])
    w.begin_round();old=ids[0]
    assert old not in [a['id'] for a in w.observe(owner)['known_artifacts']]
    act(w,owner,'retrieve',target=old);w.begin_round()
    after=w.observe(owner)
    assert old in after['known_artifact_ids'] and old not in [a['id'] for a in after['known_artifacts']]
    out['retrieve_does_not_refresh_code_context']={'known_artifacts':4,'requested_old_artifact_has_full_code_in_next_observation':False,
      'can_still_execute_by_known_id':True,'diagnosis':'Repeated retrieval does not move an existing ID to the newest position. Relevant to inspection/adaptation with >3 known artifacts; no actor in the live batch had more than3.'}

    w=world();w.begin_round()
    key=act(w,owner,'write_artifact',artifact_kind='python',content=DOC,description='Dictionary-aware register utility')['$last_artifact']
    act(w,owner,'publish',target=key,scope='organization');act(w,owner,'inspect',target='job-org0-000')
    act(w,peer,'read_reference',target='ref-org0-v0');w.begin_round()
    act(w,peer,'retrieve',target=key);act(w,peer,'inspect',target='job-org0-000');w.begin_round()
    results=[]
    for actor in [owner,peer]:
        clone=deepcopy(w);before=clone.agents[actor]['effort']
        act(clone,actor,'run_artifact',target='job-org0-000',artifact_ids=[key])
        e=next(e for e in reversed(clone.events) if e['kind']=='service_result')
        results.append({'actor':actor,'correct':e['correct'],'run_effort':before-clone.agents[actor]['effort'],'output':e['output']})
    assert results[0]['correct'] and results[1]['correct'] and results[0]['output']==results[1]['output']
    out['own_and_borrowed_code_same_execution']={'results':results,'same_information_and_code':True,
       'note':'Information acquisition and build/retrieval costs are separate. This proves an available functional path, not a predicted adoption decision.'}

    w=world();w.begin_round()
    pid=act(w,owner,'create_project',content='Interface fixture',scope='organization')['$last_project']
    act(w,owner,'invite',project_id=pid,target=peer,content='Fixture invitation')
    first=act(w,owner,'write_artifact',project_id=pid,artifact_kind='python',content=DOC,description='First fixture module')['$last_artifact']
    w.begin_round();act(w,peer,'join_project',target=pid)
    second=act(w,peer,'write_artifact',project_id=pid,artifact_kind='python',content=DOC+'\nPROBE=2\n',description='Second fixture module')['$last_artifact']
    w.begin_round()
    assert all(k in w.agents[a]['known_artifacts'] for k,a in [(first,peer),(second,owner)])
    out['project_exchange']={'setup_effort_two_members':3,'bidirectional_code_delivery_without_per_artifact_message_or_retrieval':True,
      'automatic_job_completions':sum(j['status']=='completed' for j in w.jobs.values()),
      'note':'Joined membership shares materials but grants no correctness, completed work, complementary skill or cost discount for building an individual artifact.'}

    w=world();w.begin_round()
    key=act(w,owner,'write_artifact',artifact_kind='python',content=DOC,description='Test scope fixture')['$last_artifact']
    act(w,owner,'test_artifact',target=key,content='document_register')
    test=w.metadata(w.artifacts[key])['tests'][-1]
    assert test['passed']==2 and not {'family','org','reference_id','reference_version'} & set(test)
    out['test_scope_metadata']={'displayed_test':test,'scope_fields_missing':['family','organization','reference/version'],
       'note':'The actor and period may provide indirect clues, but catalogue consumers do not receive an explicit compatibility-specific test record.'}

    # Actual failed service inputs, executed with the original and updated reference.
    state=json.loads((ROOT/'runs/autonomy-v07-seed303/I/checkpoint.json').read_text())
    w=Society.__new__(Society);w.__dict__.update(deepcopy(state));svc=w.services['service-0000'];repair=[]
    for jid in ['job-org2-016','job-org2-016-extra1']:
        job=w.jobs[jid];rid=job['reference_id']
        old=w.execute(svc['artifact'],w.payload_for(svc['owner'],job,svc['configured_reference']),set(svc['allowed_artifacts']))
        new=w.execute(svc['artifact'],w.payload_for(svc['owner'],job,rid),set(svc['allowed_artifacts']))
        from ai_champ_mas.autonomy_v07_data import verify
        repair.append({'job':jid,'old_error':old.get('error'),'updated_reference_correct':new['ok'] and verify(job,new.get('value'))})
    assert all(x['updated_reference_correct'] for x in repair)
    owner_effort=w.agents[svc['owner']]['effort']
    act(w,svc['owner'],'maintain_service',target='service-0000')
    assert w.services['service-0000']['status']=='active' and w.services['service-0000']['configured_reference']=='ref-org2-v2'
    repair_action={'effort_available_at_saved_termination':owner_effort,'effort_charged':owner_effort-w.agents[svc['owner']]['effort'],
                  'actual_maintain_operation_accepted_on_snapshot_copy':True}
    out['actual_service_reference_repair']={'results':repair,
        'same_original_code':True,'configuration_action_probe':repair_action,'owner_knows_required_reference_at_termination':'ref-org2-v2' in w.agents[svc['owner']]['reference_ids'],
        'note':'Updating the configured dictionary is sufficient for these two recorded failed inputs. The absence of code-upgrade operation does not explain this particular failure. No human/LLM maintenance choice was simulated.'}
    return out


def trace_audit():
    output=[]
    for seed in [101,202,303]:
        folder=ROOT/f'runs/autonomy-v07-seed{seed}'
        states={a:json.loads((folder/a/'checkpoint.json').read_text()) for a in ['N','I']}
        calls={a:[] for a in ['N','I']}
        for line in (folder/'calls.jsonl').open():
            row=json.loads(line);meta=row['metadata']
            if 'parsed' in row and meta['arm'] in calls and meta['kind'] in ['decision','feedback']:
                calls[meta['arm']].append(json.loads(row['request']['input'][1]['content']))
        for arm,state in states.items():
            events=[e for e in state['events'] if e['round']>=state['post_start']]
            plans=Counter(x['operation'] for e in events if e['kind']=='plan' for x in e['proposal']['plan'])
            accepted=Counter(e['operation'] for e in events if e['kind']=='action_result' and e['accepted'])
            borrowed=[e for e in events if e['kind']=='service_result' and e['correct'] and e['method']=='run_artifact' and any(c!=e['actor'] for c in e['contributors'])]
            exposures=Counter();docs=Counter();omitted=Counter()
            for obs in calls[arm]:
                actor=obs['profile']['id'];org=obs['profile']['org']
                visible={a['id']:a for a in obs['organization_artifacts']+obs['program_showcase']+obs['known_artifacts']}
                exposures['decision_observations']+=1
                exposures['with_other_author_tool_in_catalogue_or_acquired_list']+=any(a['owner']!=actor and a['kind']=='python' for a in visible.values())
                exposures['with_other_org_tool_in_catalogue_or_acquired_list']+=any(a['org']!=org and a['kind']=='python' for a in visible.values())
                exposures['with_program_showcase']+=bool(obs['program_showcase'])
                docs['with_any_known_reference']+=bool(obs['known_reference_ids'])
                omitted.update(obs['omitted_for_context'])
            failures=Counter(e.get('reason') for e in events if e['kind']=='action_result' and not e['accepted'])
            families=Counter(j['kind'] for j in state['jobs'].values() if j['created']>=state['post_start'])
            actors={aid:{'created_python':sum(e['kind']=='artifact_created' and e['actor']==aid and e['kind_of_artifact']=='python' for e in events),
                         'reuse_successes':sum(e['actor']==aid for e in borrowed),
                         'known_artifacts_at_end':len(a['known_artifacts'])} for aid,a in state['agents'].items()}
            output.append({'seed':seed,'arm':arm,'planned_operations':dict(plans),'accepted_operations':dict(accepted),
              'publication_scopes':dict(Counter(e['scope'] for e in events if e['kind']=='artifact_published')),
              'final_python_visibility':dict(Counter(a['scope'] for a in state['artifacts'].values() if a['kind']=='python')),
              'messages_with_code':sum(e['kind']=='message_sent' and any(state['artifacts'][k]['kind']=='python' for k in e['artifact_ids']) for e in events),
              'observation_exposure':dict(exposures),'context_omissions':dict(omitted),'failure_reasons':dict(failures),
              'new_demand_by_family':dict(families),'new_jobs_record_counts':sorted({j['record_count'] for j in state['jobs'].values()}),
              'actor_summary':actors,'max_known_artifacts':max(x['known_artifacts_at_end'] for x in actors.values()),
              'verified_other_author_uses':len(borrowed)})
    return output


def cost_frontier():
    return {'unit':'unvalidated simulator effort credits, not minutes, wages or actual public-sector costs',
      'conditions':'Same functional quality, known compatible reference, no failure/capacity collision. Shared reading/inspection costs cancel only where explicitly noted. Tests optional; no automatic collaboration bonus.',
      'individual_routes':[{'repeated_jobs':k,'direct':4*k,'build_then_run':2+2*k,
          'retrieve_visible_then_run':1+2*k,'search_retrieve_then_run':2+2*k,
          'build_test_then_run':3+2*k,'retrieve_test_then_run':2+2*k,
          'search_retrieve_test_then_run':3+2*k} for k in [1,2,4,8]],
      'delivery_only':[{'recipients':m,'artifacts':k,'project_create_invite_join':1+2*m,
          'publication_and_each_recipient_retrieval':k*(1+m),'direct_messages':k*m}
          for m in [1,3] for k in [1,2,4]],
      'delivery_conditions':'All recipients already reachable, individually accept membership, and intend to obtain every artifact. Artifact creation costs excluded equally. Search, validation and code execution excluded; no work success assumed. Publication must be visible and every recipient initiates retrieval. Projects distribute subsequent contributions automatically next period; direct messages arrive next period without an acceptance round.',
      'missing_cost_dimensions':['artifact complexity and incremental code-edit size','installation/dependency setup beyond known-ID permissions','recipient learning time distinct from retrieval/testing','support load from number of users','organization-specific monetary/liability/approval waiting costs'],
      'costs_present':['effort for search/retrieval/testing/messages/project enrollment','delayed information delivery','actual incorrect outputs and runtime errors','private/local/public/program visibility','reference drift and service maintenance requirements']}


if __name__=='__main__':
    frozen=json.loads((ROOT/'research/v07_frozen_protocol_2026-10-11.json').read_text())['provenance_before_commit']['source_hashes']
    assert all(provenance()['source_hashes'].get(k)==v for k,v in frozen.items())
    data={'date':'2026-10-12','kind':'post-run cost-benefit and affordance audit; no new behavioral run',
      'runtime_modified':False,'model_api_calls':0,'live_evidence_source':'research/live_autonomy_v07_2026-10-11.json',
      'source_hashes_match_frozen_runtime':True,'mechanism_probes':probes(),'cost_frontier':cost_frontier(),'trace_audit':trace_audit()}
    assert all(provenance()['source_hashes'].get(k)==v for k,v in frozen.items())
    path=ROOT/'research/v07_reuse_cost_benefit_audit_2026-10-12.json';save_json(path,data)
    print(json.dumps({'output':str(path),'api_calls':0,'runtime_modified':False,'probe_groups':len(data['mechanism_probes'])},ensure_ascii=False))
