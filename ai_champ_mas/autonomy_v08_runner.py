from datetime import datetime,timezone
from pathlib import Path
import json

from .autonomy_v08 import Society
from .autonomy_analysis import compare
from .autonomy_v08_analysis import summarize,portfolio_assay
from .provider import OpenAIClient,ReplayClient,ProviderError,save_json,append_json,digest


def validate_config(c):
    if c.get('environment')!='autonomous_v08':raise ValueError('v0.8 environment required')
    template=json.loads((Path(__file__).resolve().parent.parent/'configs/autonomy_v08_seed101.json').read_text())
    if set(c)!=set(template):raise ValueError('v0.8 configuration fields do not match')
    for k in ['organizations','staff_per_organization','pre_rounds','post_rounds','active_rounds','effort_per_round',
              'jobs_per_org_period','claim_duration_periods','reference_change_periods','service_lease_periods','transport_concurrency','max_microactions','max_calls','max_output_tokens','max_input_chars','timeout_seconds','execution_slots_per_org']:
        if type(c[k]) is not int or c[k]<1:raise ValueError('invalid v0.8 config: '+k)
    if c['organizations']!=3 or c['staff_per_organization']<2:raise ValueError('initial v0.8 implementation requires three organizations and distinct current/prior cohorts')
    if c['training_session_rounds']!=sorted(set(c['training_session_rounds'])) or len(c['training_session_rounds'])!=4:raise ValueError('four distinct course windows required')
    if max(c['training_session_rounds'])>=c['active_rounds'] or c['active_rounds']>c['post_rounds']:raise ValueError('course/support schedule invalid')
    if c['max_microactions']!=6:raise ValueError('schema permits six actions')
    allowed={'training','training_network','alumni_lectures','hackathon','repository','lab','certification'}
    if not isinstance(c['components'],list) or not set(c['components'])<=allowed or len(set(c['components']))!=len(c['components']):raise ValueError('unknown/repeated component')
    for k in ['seed','training_slots_per_round','guest_slots_per_cohort','hackathon_capacity','lab_extra_slots_per_org','hackathon_round']:
        if type(c[k]) is not int or c[k]<0:raise ValueError('invalid v0.8 config: '+k)
    if min(c['training_session_rounds'])<0 or c['hackathon_round']>=c['active_rounds']:raise ValueError('event schedule outside support')
    if c['model']!='gpt-6-luna' or c['reasoning_effort']!='medium':raise ValueError('freeze the approved model/effort for this check')
    if c['training_slots_per_round'] < c['organizations'] or c['hackathon_capacity'] < c['organizations']:
        raise ValueError('scheduled enrolled cohort must fit institutional capacities')
    if c['effort_per_round'] < 2:raise ValueError('scheduled duties require two credits')
    if c['transport_concurrency']>4:raise ValueError('at most four transport workers per block')
    if c['max_calls']<2*c['organizations']*(c['staff_per_organization']+1)*(c['pre_rounds']+2*c['post_rounds']):raise ValueError('cap cannot fit bounded decision opportunities')
    return c


def preflight(c):
    n=c['organizations']*(c['staff_per_organization']+1);slots=n*(c['pre_rounds']+2*c['post_rounds'])
    return {'environment':'autonomous_v08','agents':n,'decision_slots':slots,'maximum_model_calls':slots*2,
            'configured_call_cap':c['max_calls'],'optional_allowance':'one follow-up decision OR AI service per agent-period','model':c['model'],'reasoning_effort':c['reasoning_effort'],
            'delivery_estimand':'Assigned course instruction and a scheduled clinic; lecturers author contributions, downstream action stays autonomous',
            'jobs_per_org_period':c['jobs_per_org_period'],
            'code_execution':'macOS Seatbelt, restricted standard-library Python, CPU/output bounds and sampled RSS watchdog',
            'pricing_reference':{'url':'https://developers.openai.com/api/docs/pricing','checked_on':'2026-10-10',
              'usd_per_million_input':0.10,'usd_per_million_cached_input':0.01,'usd_per_million_output':0.50,'usd_per_million_cache_write':0.125},
            'cost_note':'Token-based estimate after usage; actual invoice not verified. 60k characters and 4096 output tokens per request; no automatic scaling.'}


def execute(c,out,client,progress=print):
    from .runner import provenance
    out=Path(out)
    if out.exists():raise ValueError('Output exists; refusing to overwrite')
    out.mkdir(parents=True)
    manifest={'version':'0.8.0','status':'running','live_llm':client.is_live,
        'run_kind':'live_reuse_feedback_society_block' if client.is_live else 'replay_or_fixture_not_new_evidence',
        'config':c,'transport':getattr(client,'transport',None),'preflight':preflight(c),'provenance':provenance(),'started_at':datetime.now(timezone.utc).isoformat()}
    save_json(out/'manifest.json',manifest)
    world=Society(c);worlds={}
    def advance(w,arm):
        folder=out/arm;folder.mkdir(exist_ok=True)
        start=0 if arm=='shared' and w.round==-1 else len(w.events)
        w.step(client,arm)
        for e in w.events[start:]:append_json(folder/'events.jsonl',e)
        save_json(folder/'checkpoint.json',w.snapshot())
        if progress:progress(f'{arm}: period {w.round} complete; calls={client.calls}; artifacts={len(w.artifacts)}; open={sum(j["status"]=="open" for j in w.jobs.values())}')
        manifest.update(calls=client.calls,usage=client.usage);save_json(out/'manifest.json',manifest)
    try:
        for _ in range(c['pre_rounds']):advance(world,'shared')
        prefix=world.snapshot();save_json(out/'branch_point.json',prefix)
        manifest['branch_point_hash']=digest(prefix)
        worlds={arm:world.branch(arm=='I') for arm in ['N','I']}
        manifest['arm_prefix_hashes']={arm:digest({**w.snapshot(),'post_start':prefix['post_start'],'components':prefix['components']}) for arm,w in worlds.items()}
        for i in range(c['post_rounds']):
            for arm in (['N','I'] if (i+c['seed'])%2==0 else ['I','N']):advance(worlds[arm],arm)
        summaries={arm:summarize(w) for arm,w in worlds.items()}
        for arm,w in worlds.items():
            save_json(out/arm/'summary.json',summaries[arm]);save_json(out/arm/'portfolio_assay.json',portfolio_assay(w))
        save_json(out/'comparison.json',compare(summaries))
        manifest.update(status='completed',final_state_hashes={arm:digest(w.snapshot()) for arm,w in worlds.items()})
    except BaseException as error:
        manifest.update(status='incomplete',failure_type=type(error).__name__)
        for arm,w in (worlds or {'shared':world}).items():save_json(out/f'incomplete-{arm}.json',w.snapshot())
        raise
    finally:
        manifest.update(calls=client.calls,usage=client.usage,ended_at=datetime.now(timezone.utc).isoformat());save_json(out/'manifest.json',manifest)
    return manifest


def run_live(c,out,key,progress=print):
    from .resume import PrefixThenLive
    return execute(c,out,PrefixThenLive(None,out,c,key),progress)


def replay(source,out,progress=print):
    source=Path(source);original=json.loads((source/'manifest.json').read_text())
    if original['status']!='completed':raise ValueError('Only completed runs can be replayed')
    client=ReplayClient(source/'calls.jsonl');result=execute(original['config'],out,client,progress)
    if client.calls!=len(client.records) or result['final_state_hashes']!=original['final_state_hashes']:
        result['status']='replay_mismatch';save_json(Path(out)/'manifest.json',result);raise ProviderError('Replay mismatch')
    result['replay_matches']=str(source.resolve());save_json(Path(out)/'manifest.json',result);return result
