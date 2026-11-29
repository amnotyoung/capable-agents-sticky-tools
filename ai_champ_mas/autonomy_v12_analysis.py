"""All-cell outcomes, structural NA and receipt-cohort censoring."""
from .autonomy_v11_analysis import summarize as previous, portfolio_assay
from .autonomy_v12_schema import VARIANTS

STRUCTURAL = ['projects_created', 'project_joins', 'workspaces_with_multiple_contributors', 'proposed_services', 'unique_approved_services', 'operational_successes', 'operational_failures', 'operational_services_ever_used', 'service_maintenance_actions', 'service_pauses_by_reason', 'agent_service_withdrawals', 'final_service_states', 'report_count', 'report_units', 'reports_exceeding_organization_cumulative_bound', 'reports_exceeding_cited_evidence', 'support_requests', 'support_replies', 'work_items_opened', 'work_item_contributions', 'service_revisions_staged', 'service_versions_deployed', 'support_effort', 'report_audit', 'legacy_strict_report_audit']

def receipt_cohort(world):
    rows=[]
    for r in world.acquisition_log:
        if r['actor'] not in world.focal_agents: continue
        uses=[e for e in world.events if e['round']>=r['period'] and e['actor']==r['actor'] and
              e['kind']=='service_result' and e['correct'] and e['method'] in ['run_artifact','run_workflow'] and
              r['artifact_id'] in e['executed_artifacts']]
        first=min((e['round'] for e in uses),default=None)
        prepared=[e for e in world.events if e['kind']=='artifact_prepared' and e['actor']==r['actor'] and e['artifact_id']==r['artifact_id']]
        rows.append({**r,'post_receipt_period':r['period']-world.post_start+1,
            'first_prepared':min((e['round'] for e in prepared),default=None),
            'first_correct_use':first,'time_or_censor':(first if first is not None else world.round)-r['period'],
            'right_censored':first is None,'observed_periods_including_receipt':world.round-r['period']+1,
            'correct_use_events':len(uses), 'distinct_correct_use_periods':len({e['round'] for e in uses})})
    eligible=[r for r in rows if r['observed_periods_including_receipt']>=8]
    return {'rows':rows,'recipients_versions':len(rows),
        'any_use_fraction':sum(not r['right_censored'] for r in rows)/len(rows) if rows else None,
        'complete_8period_denominator':len(eligible),'late_excluded_8period':len(rows)-len(eligible),
        'conversion_within_8periods':sum(r['first_correct_use'] is not None and r['time_or_censor']<8 for r in eligible)/len(eligible) if eligible else None,
        'note':'First actual acquisition of each immutable executable version, repeated deliveries do not reset. Conditional descriptions are not causal mediation. Zero receipts gives NA.'}

def summarize(world):
    s=previous(world)
    ev=[e for e in world.events if e['round']>=world.post_start]
    s['claim']='Prespecified eight-block architecture comparison in synthetic societies; no real-policy causal estimate.'
    s['variant']=world.config['variant'];s['post_periods']=world.round-world.post_start+1
    s['failure_feedback_additional_decisions']=sum(e['kind']=='failure_feedback_enabled' for e in ev)
    s['ontime_correct']=sum(e['kind']=='service_result' and e['correct'] and e['on_time'] for e in ev)
    arrivals=[j for j in world.jobs.values() if j['created']>=world.post_start]
    s['arrivals']=len(arrivals)
    s['arrival_cohort_completed_fraction']=sum(j['status']=='completed' for j in arrivals)/len(arrivals)
    s['receipt_cohort']=receipt_cohort(world)
    s['structurally_unavailable_metrics']=[]
    if VARIANTS[world.config['variant']][0]:
        for key in sorted(set(STRUCTURAL)):
            if key in s:s[key]=None;s['structurally_unavailable_metrics'].append(key)
    return s

def compare(arms):
    keys=['completed_service_requests','ontime_correct','arrival_cohort_completed_fraction','verified_ai_user_auc',
          'nonparticipant_sustained_reuse_auc','verified_reuse_events','python_artifacts_created','workflow_artifacts_created',
          'voluntary_direct_messages','backlog','focal_nontransfer_effort','external_nontransfer_effort']
    return {'label':'Matched synthetic I-minus-N','differences':{k:arms['I'][k]-arms['N'][k] for k in keys}}
