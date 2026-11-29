from collections import Counter
from .autonomy_v08_analysis import summarize as previous_summary
from .autonomy_v10_data import FAMILIES, reference, score


def summarize(world):
    result = previous_summary(world)
    events = [e for e in world.events if e['round'] >= world.post_start]
    successes = [e for e in events if e['kind'] == 'service_result' and e['correct']]
    reuse = [e for e in successes if e['method'] in ['run_artifact', 'run_workflow']
             and any(a != e['actor'] for a in e['contributors'])]
    periods = result['trajectory']
    external = set(world.alumni)
    costs = {'focal': Counter(), 'external': Counter()}
    for e in events:
        if e['kind'] == 'effort_spent':
            costs['external' if e['actor'] in external else 'focal'][e['operation']] += e['units']
    external_reuse = [e for e in reuse if any(a in external for a in e['contributors'])]
    internal_cross = [e for e in reuse if any(a not in external and world.agents[a]['org'] != world.agents[e['actor']]['org']
                                             for a in e['contributors'])]
    result.update(
        claim='Frozen v0.11 engineering pilot: empirically informed contexts, not calibrated human skills or policy effects.',
        focal_agents=len(world.focal_agents), external_agents=len(world.alumni),
        verified_ai_user_auc=sum(t['verified_ai_user_coverage'] for t in periods)/len(periods),
        nonparticipant_sustained_reuse_auc=sum(t['nonparticipant_reuse_coverage'] for t in periods)/len(periods),
        verified_reuse_events=len(reuse), cross_organization_reuse_events=len([
            e for e in reuse if any(world.agents[c]['org'] != world.agents[e['actor']]['org'] for c in e['contributors'])]),
        internal_cross_organization_reuse_events=len(internal_cross),
        external_author_reuse_events=len(external_reuse),
        verified_reuse_event_ids=[e['id'] for e in reuse],
        workflow_artifacts_created=sum(e['kind'] == 'artifact_created' and e['kind_of_artifact'] == 'workflow' for e in events),
        workflow_successes=sum(e['method'] == 'run_workflow' for e in successes),
        reviewed_ai_successes=sum(e['method'] == 'submit_ai' for e in successes),
        explicit_ai_service_calls=sum(e['kind'] == 'ai_service_used' or e['kind'] == 'workflow_execution' for e in events),
        method_successes=dict(Counter(e['method'] for e in successes)),
        family_successes=dict(Counter(e['kind_of_service'] for e in successes)),
        focal_effort_by_operation=dict(costs['focal']),
        external_effort_by_operation=dict(costs['external']),
        focal_nontransfer_effort=sum(costs['focal'].values())-costs['focal']['allocate'],
        external_nontransfer_effort=sum(costs['external'].values())-costs['external']['allocate'],
        split_work_investments=sum(e['kind'] == 'work_invested' for e in events),
        split_work_finished=sum(e['kind'] == 'work_finished' for e in events),
        split_work_discarded=sum(e['kind'] == 'work_discarded' for e in events),
        split_work_obsolete=sum(e['kind'] == 'work_obsolete' for e in events),
        split_work_open_at_end=sum(w['status'] == 'open' for w in world.work_records.values()),
        sunk_effort_in_obsolete_or_discarded_work=sum(w['invested'] for w in world.work_records.values() if w['status'] in ['obsolete', 'discarded']),
        self_study_actions=sum(e['kind'] == 'material_studied' for e in events),
        ordinary_sandbox_requests=sum(e['kind'] == 'sandbox_requested' for e in events),
        ordinary_external_contact_discoveries=sum(e['kind'] == 'contact_discovered' for e in events),
        reference_requests=sum(e['kind'] == 'reference_requested' for e in events),
        focal_remaining_effort=sum(e['remaining'] for e in events if e['kind'] == 'period_budget_closed' and not e['external']),
        external_remaining_effort=sum(e['remaining'] for e in events if e['kind'] == 'period_budget_closed' and e['external']),
        full_completion_and_item_accuracy_are_separate=True,
        item_scores=[{k: e[k] for k in ['id', 'round', 'actor', 'job_id', 'method', 'correct', 'correct_items', 'expected_items', 'extra_items']}
                     for e in events if e['kind'] == 'service_result'],
        stage_successes={stage: dict(Counter(e['method'] for e in successes if (e['round']-world.post_start < world.config['active_rounds']) == active))
                         for stage, active in [('support', True), ('after_support', False)]},
        actor_groups={'focal': world.focal_agents, 'external': world.alumni, 'nominees': world.nominees},
        measurement_change='Unlike v0.8, a personal-code runtime failure also emits a failed service_result; do not compare raw failed-attempt counts across versions.')
    snapshots = [e for e in events if e['kind'] == 'opportunity_snapshot' and e['phase'] == 0]
    stage_fields = ['discoverable_other_executable', 'visible_other_executable',
                    'acquired_other_executable', 'prepared_other_executable',
                    'recorded_test_support_with_inputs']
    result['reuse_opportunities'] = {
        'focal_actor_period_denominator': len(snapshots),
        'actor_periods_with_any': {field: sum(bool(e[field]) for e in snapshots) for field in stage_fields},
        'no_discoverable_other_executable': sum(not e[stage_fields[0]] for e in snapshots),
        'scope': 'First decision snapshots; no use is not classified as refusal. Prior tests do not certify current suitability.'}
    memory = [e for e in events if e['kind'] == 'memory_retrieved']
    result['memory_retrieval'] = {'actions': len(memory), 'with_hits': sum(bool(e['record_ids']) for e in memory),
        'by_actor': dict(Counter(e['actor'] for e in memory)),
        'by_record_kind': dict(Counter(k for e in memory for k in e['record_kinds']))}
    result['recurring_work'] = {'span': world.config['recurrence_span'],
        'new_requests_with_predecessor': sum(j['created'] >= world.post_start and
            'previous_job_id' in j['payload']['source_series'] for j in world.jobs.values()),
        'complete_independent_inputs': True}
    result['decision_flow'] = {'decision_counts': dict(Counter(e['decisions_used'] for e in events if e['kind']=='decision_flow_stopped')),
        'stop_reasons': dict(Counter(e['reason'] for e in events if e['kind']=='decision_flow_stopped')),
        'phase_counts': dict(Counter(e['phase'] for e in events if e['kind']=='plan')),
        'extra_feedback_after_phase1': sum(e['kind']=='plan' and e['phase']>1 for e in events)}
    result['improvement_planning'] = {'updates': sum(e['kind']=='improvement_agenda_updated' for e in events),
        'actors_with_agenda': sum(x is not None for x in world.improvement_agendas.values()),
        'final_agendas': world.improvement_agendas,
        'note': 'Self-authored intentions/statuses, not verified improvements or team formation.'}
    result['case_access'] = {'requests': sum(e['kind']=='case_access_requested' for e in events),
        'grants': sum(e['kind']=='case_access_responded' and e['decision']=='grant' for e in events),
        'declines': sum(e['kind']=='case_access_responded' and e['decision']=='decline' for e in events),
        'external_source_reads': sum(e['kind']=='case_source_read' and e['external'] for e in events),
        'mentor_known_jobs': {a: len(world.agents[a]['known_jobs']) for a in world.alumni},
        'requests_at_end': list(world.access_requests.values())}
    return result


def portfolio_assay(world):
    rows = []
    for key, artifact in world.artifacts.items():
        if artifact['kind'] != 'python':
            continue
        tests = []
        for family in FAMILIES:
            for extra in [500, 501]:
                job = world.make_job(world.round+100, artifact['org'], extra, True, family)
                payload = {**job['payload'], 'dictionary': reference(artifact['org'],
                    max(0, (world.round+100)//world.config['reference_change_periods']))}
                output = world.execute(key, payload, set(world.artifacts))
                tests.append({'family': family, 'passed': output['ok'] and score(job, output.get('value'))['correct'],
                              'error': output.get('error')})
        rows.append({'artifact_id': key, 'owner': artifact['owner'], 'content_hash': artifact['content_hash'], 'tests': tests})
    return {'kind': 'frozen_Python_portfolio_distinct_inputs_with_reference', 'model_calls': 0, 'artifacts': rows,
            'artifacts_passing_at_least_one_case': sum(any(t['passed'] for t in r['tests']) for r in rows),
            'workflow_scope': 'Workflow correctness comes from actual logged runs/tests; this Python-only assay does not give untested workflows a zero score.'}


def compare(arms):
    names = ['completed_service_requests', 'direct_successes', 'automated_successes', 'workflow_successes',
             'reviewed_ai_successes', 'operational_successes', 'verified_ai_user_auc', 'nonparticipant_sustained_reuse_auc',
             'verified_reuse_events', 'internal_cross_organization_reuse_events', 'external_author_reuse_events',
             'python_artifacts_created', 'workflow_artifacts_created', 'projects_created', 'voluntary_direct_messages',
             'split_work_finished', 'backlog', 'focal_nontransfer_effort', 'external_nontransfer_effort']
    return {'label': 'Descriptive matched-pair I-minus-N, not a human policy-effect estimate',
            'differences': {k: arms['I'][k]-arms['N'][k] for k in names}}
