"""Pure observation-to-display transform: no world object or hidden-data access."""
from copy import deepcopy


def readiness(obs):
    resource = obs['resources']
    ops = obs['operations']
    profile = obs['profile']
    inspected = {j['id']: j for j in obs['inspected_payloads']}
    queue = {j['id']: j for j in obs['organization_queue']}
    prepared = set(obs['prepared_artifact_ids'])
    rows = []
    for name in sorted(ops):
        rows.append({'operation': name, 'available_in_menu': True, 'effort_cost': ops[name]['effort'],
                     'remaining_effort': resource['effort'],
                     'cost_affordable_now': None if ops[name]['effort'] is None else resource['effort'] >= ops[name]['effort']})
    jobs = []
    for jid in sorted(set(queue) | set(inspected)):
        j = queue.get(jid, inspected.get(jid))
        ref = j.get('reference_id')
        jobs.append({'id': jid, 'accessible': True, 'inspected_source_in_observation': jid in inspected,
                     'status': j['status'], 'claim': j.get('claim'),
                     'submission_role_allowed': 'submit' in ops,
                     'claimed_by_other': j.get('claim') not in [None, profile['id']],
                     'reference_id': ref,
                     'reference_acquired': None if ref is None else ref in obs['known_reference_ids'],
                     'reference_in_inspected_payload': bool(inspected[jid].get('dictionary')) if jid in inspected else None,
                     'draft_in_observation': jid in obs['ai_drafts_by_job']})
    tools = []
    for a in sorted(obs['known_artifacts'], key=lambda a:a['id']):
        tools.append({'id':a['id'], 'kind':a['kind'], 'owner':a['owner'], 'content_available':True,
                      'version_prepared':a['id'] in prepared,
                      'declared_parent_ids':deepcopy(a['parents']),
                      'parents_with_visible_preparation':[p for p in a['parents'] if p in prepared],
                      'visible_tests':deepcopy(a['tests']),
                      'sandbox_required':a['kind']=='python'})
    return {'meaning':'Observation-time facts, not recommendations, correctness promises or future resource reservations. Operation-specific contracts still apply.',
            'decision_slots_remaining_including_this':obs['decision_flow']['maximum']-obs['decision_flow']['used_in_period'],
            'resources':deepcopy(resource), 'ai_tool_call_available':obs['ai_tool_call_available'],
            'role_authority':'External alumni cannot submit internal jobs. Internal members may submit accessible inspected open unclaimed jobs, including granted cross-organization jobs.',
            'operations':rows, 'jobs':jobs, 'artifacts':tools,
            'acquired_reference_ids':list(obs['known_reference_ids']),
            'pending_reference_requests':deepcopy(obs['pending_reference_requests']),
            'work_records':[{'id':w['id'],'invested':w['invested'],'required':w['required'],
                             'commit_cost':0,'fully_funded':w['invested']==w['required']} for w in sorted(obs['work_records'],key=lambda w:w['id'])]}
