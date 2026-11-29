from copy import deepcopy
from .autonomy_v10_schema import PLAN as PREVIOUS, AI_OUTPUT
from .schema import obj, string, array

PLAN = deepcopy(PREVIOUS)
PLAN['properties']['plan']['maxItems'] = 1
PLAN['properties']['plan']['items']['properties']['operation']['enum'] += [
    'request_job_access', 'respond_access_request', 'read_case']
AGENDA = obj({
    'status': {'type': 'string', 'enum': ['considering', 'active', 'paused', 'completed', 'abandoned']},
    'problem': string(350), 'desired_change': string(350), 'approach': string(600),
    'next_checkpoint': string(350), 'evidence_ids': array(string(120), 6)})
AGENDA['type'] = ['object', 'null']
PLAN['properties']['improvement_update'] = AGENDA
PLAN['required'].append('improvement_update')
