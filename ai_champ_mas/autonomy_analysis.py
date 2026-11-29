from collections import Counter
from .autonomy_data import make_request,verify


def summarize(world):
    start=world.post_start or 0
    ev=[e for e in world.events if e['round']>=start]
    results=[e for e in ev if e['kind']=='service_result']
    reuse=[e for e in results if e['correct'] and e['method']=='run_artifact' and any(c!=e['actor'] for c in e['contributors'])]
    cross=[e for e in reuse if any(world.agents[c]['org']!=world.agents[e['actor']]['org'] for c in e['contributors'])]
    trajectory=[t for t in world.trajectory if t['period']>=start]
    actor_profiles={aid:dict(Counter(e['operation'] for e in ev if e['kind']=='action_result' and e['actor']==aid and e['accepted'])) for aid in world.agents}
    return {'measurement_window':'post_branch','claim':'One engineering pair; no population inference or real-policy effectiveness claim.',
        'sustained_verified_reuse_auc':sum(t['reuse_coverage'] for t in trajectory)/len(trajectory) if trajectory else 0,
        'verified_reuse_events':len(reuse),'cross_organization_reuse_events':len(cross),
        'first_cross_organization_reuse_period':min((e['round'] for e in cross),default=None),
        'completed_service_requests':sum(e['correct'] for e in results),'failed_service_attempts':sum(not e['correct'] for e in results),
        'automated_successes':sum(e['correct'] and e['method']=='run_artifact' for e in results),
        'direct_successes':sum(e['correct'] and e['method']=='submit' for e in results),
        'projects_created':sum(e['kind']=='project_created' for e in ev),'project_joins':sum(e['kind']=='project_joined' for e in ev),
        'artifacts_created':sum(e['kind']=='artifact_created' for e in ev),
        'python_artifacts_created':sum(e['kind']=='artifact_created' and e['kind_of_artifact']=='python' for e in ev),
        'artifact_versions_at_end':len(world.artifacts),'unique_content_hashes_at_end':len({a['content_hash'] for a in world.artifacts.values()}),
        'explicit_ai_service_calls':sum(e['kind']=='ai_service_used' for e in ev),
        'training_attendances':sum(e['kind']=='training_attended' for e in ev),'missed_course_duties':sum(e['kind']=='course_duty_missed' for e in ev),
        'guest_lectures':sum(e['kind']=='guest_lecture_admitted' for e in ev),'hackathon_attendances':sum(e['kind']=='hackathon_admitted' for e in ev),
        'messages_sent':sum(e['kind']=='message_sent' for e in ev),'effort_spent':sum(e['units'] for e in ev if e['kind']=='effort_spent'),
        'rejected_actions':sum(e['kind']=='action_result' and not e['accepted'] for e in ev),
        'code_execution_failures':sum(e['kind']=='code_execution' and not e['result']['ok'] for e in ev),
        'backlog':trajectory[-1]['backlog'] if trajectory else None,'overdue':trajectory[-1]['overdue'] if trajectory else None,
        'action_profiles_not_fixed_role_labels':actor_profiles,'verified_reuse_event_ids':[e['id'] for e in reuse],
        'trajectory':trajectory,'interpretation':'Code creation, AI assistance, actual executed reuse and social exposure are separate. Parent declarations alone do not establish reuse.'}


def portfolio_assay(world):
    """No author/model calls; an unseen deterministic battery after the last period."""
    results=[]
    for key,artifact in world.artifacts.items():
        if artifact['kind']!='python':continue
        tests=[]
        for o in range(3):
            for period in [100,104]:
                job=make_request(world.config['seed']+10000,period,f'org{o}',True)
                result=world.execute(key,job['payload'],set(world.artifacts))
                tests.append({'family':job['kind'],'passed':result['ok'] and verify(job,result.get('value')),'error':result.get('error')})
        results.append({'artifact_id':key,'owner':artifact['owner'],'content_hash':artifact['content_hash'],'tests':tests})
    return {'kind':'frozen_portfolio_unseen_inputs_no_author_repair','model_calls':0,'artifacts':results,
            'artifacts_passing_at_least_one_case':sum(any(t['passed'] for t in a['tests']) for a in results),
            'note':'Passing a finite case is not universal validation; tests include service families a specialist tool may not support.'}


def compare(arms):
    keys=['sustained_verified_reuse_auc','verified_reuse_events','cross_organization_reuse_events',
          'completed_service_requests','failed_service_attempts','python_artifacts_created','projects_created','messages_sent','backlog','effort_spent']
    return {'label':'Single matched-pair I-minus-N description, not inferential evidence',
            'differences':{k:arms['I'][k]-arms['N'][k] for k in keys}}
