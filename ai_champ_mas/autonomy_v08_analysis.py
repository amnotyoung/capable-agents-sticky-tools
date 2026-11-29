from collections import Counter
from .autonomy_v07_analysis import summarize as legacy_summary,portfolio_assay


def semantic_report_audit(world):
    rows=[]
    for report in world.reports:
        if report['period']<world.post_start:continue
        end=next(i for i,e in enumerate(world.events) if e['kind']=='work_report_submitted' and e['report']['id']==report['id'])
        events=world.events[:end];artifacts=set();jobs=set();activities=set();aliases={};groups={};services={};training={}
        for e in events:
            local=e['actor'] in world.agents and world.agents[e['actor']]['org']==report['org']
            if e['kind']=='plan':groups[e['actor']]=[]
            elif e['kind']=='action_result':
                group=groups.get(e['actor'],[])
                if local and e['accepted']:
                    activities.add(e['id']);aliases[e['id']]={'activities':{e['id']},'jobs':set(),'tools':set()}
                    for x in group:
                        aliases.setdefault(x['id'],{}).setdefault('activities',set()).add(e['id'])
                        if x['kind']=='service_result' and x['correct']:aliases[e['id']]['jobs'].add(x['job_id'])
                        if x['kind']=='artifact_created' and x['kind_of_artifact']=='python':aliases[e['id']]['tools'].add(x['artifact_id'])
                groups[e['actor']]=[]
            elif e['actor'] in groups:groups[e['actor']].append(e)
            if e['kind']=='artifact_created' and local and e['kind_of_artifact']=='python':
                artifacts.add(e['artifact_id']);aliases.setdefault(e['id'],{}).setdefault('tools',set()).add(e['artifact_id'])
            if e['kind']=='service_result' and e['correct'] and e['service_org']==report['org']:
                jobs.add(e['job_id']);aliases.setdefault(e['id'],{}).setdefault('jobs',set()).add(e['job_id'])
            if local and e['kind'] in ['training_attended','guest_lecture_admitted','hackathon_admitted']:
                activities.add(e['id']);aliases.setdefault(e['id'],{}).setdefault('activities',set()).add(e['id'])
                if e['kind']=='training_attended':training[(e['round'],e['actor'],e['session'])]=e['id']
            if local and e['kind']=='instruction_received':
                key=training.get((e['round'],e['actor'],e['session']))
                if key:aliases.setdefault(e['id'],{}).setdefault('activities',set()).add(key)
            if e['kind'] in ['service_proposed','service_version_deployed']:services[e['service_id']]=e['artifact_id']
        available={'tools':artifacts,'jobs':jobs,'activities':activities}[report['unit']];supported=set()
        for key in report['evidence']:
            if key in available:supported.add(key)
            supported.update(aliases.get(key,{}).get(report['unit'],set()) & available)
            if report['unit']=='tools' and services.get(key) in available:supported.add(services[key])
        rows.append({**report,'organization_cumulative_unit_bound':len(available),'evidence_supported_distinct_units':len(supported),
             'exceeds_cumulative_unit_bound':report['count']>len(available),'claim_exceeds_cited_evidence':report['count']>len(supported),
             'interpretation':'Unit-specific outcome aliases before submission; not a semantic truth or intention verdict.'})
    return rows


def summarize(world):
    result=legacy_summary(world);events=[e for e in world.events if e['round']>=world.post_start]
    old=result['report_audit'];rows=semantic_report_audit(world)
    result.update(claim='Frozen three-block v0.8 diagnostic; no cross-version causal or human policy estimate.',
      legacy_strict_report_audit=old,report_audit=rows,
      reports_exceeding_cited_evidence=sum(r['claim_exceeds_cited_evidence'] for r in rows),
      reports_exceeding_organization_cumulative_bound=sum(r['exceeds_cumulative_unit_bound'] for r in rows),
      preparation_actions=sum(e['kind']=='artifact_prepared' for e in events),
      revision_actions=sum(e['kind']=='artifact_revised' for e in events),
      support_requests=sum(e['kind']=='support_issue_opened' for e in events),
      support_replies=sum(e['kind']=='support_issue_response' for e in events),
      work_items_opened=sum(e['kind']=='work_item_opened' for e in events),
      work_item_contributions=sum(e['kind']=='work_item_contribution' for e in events),
      service_revisions_staged=sum(e['kind']=='service_revision_staged' for e in events),
      service_versions_deployed=sum(e['kind']=='service_version_deployed' for e in events),
      unique_approved_services=len({e['service_id'] for e in events if e['kind']=='service_reviewed' and e['decision']=='approve' or e['kind']=='service_version_deployed'}),
      publication_scopes=dict(Counter(e['scope'] for e in events if e['kind']=='artifact_published')),
      preparation_effort=sum(e['units'] for e in events if e['kind']=='effort_spent' and e['operation']=='prepare_artifact'),
      support_effort=sum(e['units'] for e in events if e['kind']=='effort_spent' and e['operation'] in ['open_issue','respond_issue']),
      revision_effort=sum(e['units'] for e in events if e['kind']=='effort_spent' and e['operation']=='revise_artifact'),
      adoption_funnel_note='Publication, visible opportunity, acquisition, preparation, tested scope and correct reuse are separate. Work-item completion is self-reported, not functional success.')
    return result
