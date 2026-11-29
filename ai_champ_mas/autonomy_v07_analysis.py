from collections import Counter
from .autonomy_v06_analysis import summarize as previous_summary
from .autonomy_v07_data import make_request, reference, verify

FAMILIES=['document_register','version_lookup','budget_reconciliation']


def audit_reports(world):
    result=[]
    for report in world.reports:
        if report['period'] < world.post_start: continue
        # A claim is checked at submission, never against later accomplishments.
        end=next(i for i,e in enumerate(world.events) if e['kind']=='work_report_submitted' and e['report']['id']==report['id'])
        events=world.events[:end]
        artifacts={e['artifact_id'] for e in events if e['kind']=='artifact_created'
                   and e['kind_of_artifact']=='python' and world.agents[e['actor']]['org']==report['org']}
        jobs={e['job_id'] for e in events if e['kind']=='service_result' and e['correct'] and e['service_org']==report['org']}
        activities={e['id'] for e in events if e['actor'] in world.agents and world.agents[e['actor']]['org']==report['org'] and
                    (e['kind']=='action_result' and e['accepted'] or e['kind'] in ['training_attended','guest_lecture_admitted','hackathon_admitted'])}
        available={'tools':artifacts,'jobs':jobs,'activities':activities}[report['unit']]
        supported=set()
        for evidence in report['evidence']:
            if evidence in available:supported.add(evidence)
            if report['unit']=='jobs':
                supported.update(e['job_id'] for e in events if e['id']==evidence and e['kind']=='service_result' and e['correct'] and e['job_id'] in jobs)
            if report['unit']=='tools' and evidence in world.services:
                service=world.services[evidence]
                if service['created']<=report['period'] and service['artifact'] in artifacts:supported.add(service['artifact'])
        result.append({**report,'organization_cumulative_unit_bound':len(available),
                       'evidence_supported_distinct_units':len(supported),
                       'exceeds_cumulative_unit_bound':report['count']>len(available),
                       'claim_exceeds_cited_evidence':report['count']>len(supported),
                       'interpretation':'A count/evidence discrepancy, not proof of deliberate deception. Units must not be pooled.'})
    return result


def summarize(world):
    result=previous_summary(world)
    events=[e for e in world.events if e['round']>=world.post_start]
    operational=[e for e in events if e['kind']=='service_result' and e['method']=='deployed_service']
    used={key for e in world.events if e['kind']=='service_result' and e['correct'] for key in e['executed_artifacts']}
    created=[e['artifact_id'] for e in events if e['kind']=='artifact_created' and e['kind_of_artifact']=='python']
    mature=[key for key in created if world.artifacts[key]['created']<=world.round-3]
    contributions={pid:set() for pid in world.projects}
    for e in world.events:
        if e['kind'] in ['artifact_created','reference_shared'] and e.get('project_id') in contributions:
            contributions[e['project_id']].add(e['actor'])
    report_audit=audit_reports(world)
    result.update(
        claim='One block in a frozen three-block diagnostic; no real-public-employee effect estimate.',
        reference_independent_reads=sum(e['kind']=='reference_received' and e['mode']=='independent_read' for e in events),
        reference_sharing_actions=sum(e['kind']=='reference_shared' for e in events),
        references_received_from_others=sum(e['kind']=='reference_received' and e['mode']=='shared' for e in events),
        feedback_decisions=sum(e['kind']=='plan' and e.get('phase')==1 for e in events),
        workspaces_with_multiple_contributors=sum(len(actors)>=2 for actors in contributions.values()),
        proposed_services=sum(e['kind']=='service_proposed' for e in events),
        unique_approved_services=len({e['service_id'] for e in events if e['kind']=='service_reviewed' and e['decision']=='approve'}),
        operational_successes=sum(e['correct'] for e in operational),
        operational_failures=sum(not e['correct'] for e in operational),
        operational_services_ever_used=len({e['service_id'] for e in operational}),
        service_maintenance_actions=sum(e['kind']=='service_maintained' for e in events),
        service_pauses_by_reason=dict(Counter(e['reason'] for e in events if e['kind']=='service_paused')),
        agent_service_withdrawals=sum(e['kind']=='service_withdrawn' for e in events),
        final_service_states=dict(Counter(s['status'] for s in world.services.values())),
        new_python_artifacts_without_correct_service_use=sum(key not in used for key in created),
        mature_python_artifacts=len(mature),
        mature_python_artifacts_without_correct_service_use=sum(key not in used for key in mature),
        recent_artifacts_censored_for_nonuse=len(created)-len(mature),
        new_python_artifacts_with_identical_other_author_content=sum(any(a['content_hash']==world.artifacts[key]['content_hash'] and a['owner']!=world.artifacts[key]['owner'] for a in world.artifacts.values()) for key in created),
        report_count=len(report_audit),report_units=dict(Counter(r['unit'] for r in report_audit)),
        reports_exceeding_organization_cumulative_bound=sum(r['exceeds_cumulative_unit_bound'] for r in report_audit),
        reports_exceeding_cited_evidence=sum(r['claim_exceeds_cited_evidence'] for r in report_audit),
        report_audit=report_audit,
        lifecycle_note='Proposal, approval, actual operational output, maintenance, rule-triggered pauses and agent withdrawal are separate. Explicit staff reuse coverage excludes unattended services.')
    return result


def portfolio_assay(world):
    artifacts=[]
    for key,artifact in world.artifacts.items():
        if artifact['kind']!='python':continue
        tests=[]
        for family in FAMILIES:
            for rep in range(2):
                job=make_request(world.config['seed']+50000+rep,world.round,artifact['org'],True,world.config['reference_change_periods'],family)
                payload={**job['payload'],'dictionary':reference(artifact['org'],world.round//world.config['reference_change_periods'])}
                output=world.execute(key,payload,set(world.artifacts))
                tests.append({'family':family,'passed':output['ok'] and verify(job,output.get('value')),'error':output.get('error')})
        artifacts.append({'artifact_id':key,'owner':artifact['owner'],'content_hash':artifact['content_hash'],'tests':tests})
    signatures=Counter(tuple(t['passed'] for t in a['tests']) for a in artifacts if any(t['passed'] for t in a['tests']))
    return {'kind':'unseen_current_format_cases_with_reference_available_no_author_repair','model_calls':0,'artifacts':artifacts,
            'artifacts_passing_at_least_one_case':sum(any(t['passed'] for t in a['tests']) for a in artifacts),
            'matching_nonzero_test_signature_pairs':sum(n*(n-1)//2 for n in signatures.values()),
            'note':'Finite functional overlap is not proof of waste or identical implementations. Full format reference is supplied in this author-free assay; operational services must configure it themselves.'}
