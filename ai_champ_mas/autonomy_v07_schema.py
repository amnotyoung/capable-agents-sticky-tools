from copy import deepcopy
from .autonomy_v06_schema import PLAN as OLD_PLAN

PLAN = deepcopy(OLD_PLAN)
PLAN['properties']['plan']['items']['properties']['operation']['enum'] += [
    'read_reference','share_reference','propose_service','test_service','review_service',
    'maintain_service','withdraw_service','submit_report']
PLAN['properties']['request_followup'] = {'type':'boolean'}
PLAN['required'].append('request_followup')
