from copy import deepcopy
from .autonomy_v08_schema import PLAN as PREVIOUS
from .schema import obj, string

PLAN = deepcopy(PREVIOUS)
STEP = PLAN['properties']['plan']['items']
STEP['properties']['operation']['enum'] += [
    'request_sandbox', 'discover_contact', 'study_material',
    'invest_work', 'finish_work', 'discard_work', 'read_work',
    'run_workflow', 'test_workflow', 'submit_ai', 'search_memory']
STEP['properties']['artifact_kind']['enum'].append('workflow')
STEP['properties']['work_id'] = string(120, True)
STEP['properties']['draft_operation'] = {
    'type': ['string', 'null'],
    'enum': ['submit', 'write_artifact', 'read_reference', 'revise_artifact', None]}
STEP['properties']['effort_units'] = {'type': 'string', 'enum': ['0', '1', '2', '3']}
STEP['required'] += ['work_id', 'draft_operation', 'effort_units']
AI_OUTPUT = obj({'content': string(10000)})

