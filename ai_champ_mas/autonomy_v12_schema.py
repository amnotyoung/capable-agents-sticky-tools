"""Prespecified peripheral-module removal; retained atomic contracts unchanged."""
from copy import deepcopy
from .autonomy_v11_schema import PLAN as LEGACY
REMOVED = frozenset(['create_project', 'join_project', 'invite', 'leave_project', 'open_work_item', 'update_work_item', 'open_issue', 'respond_issue', 'propose_service', 'test_service', 'review_service', 'maintain_service', 'withdraw_service', 'stage_service_revision', 'submit_report', 'allocate', 'request_certification', 'attend_training', 'give_guest_lecture'])
VARIANTS = {'A': (0,0,0), 'B': (1,0,0), 'C': (1,1,0), 'D': (1,0,1), 'E': (1,1,1)}
def plan_schema(simplify):
    result = deepcopy(LEGACY)
    if simplify:
        step = result['properties']['plan']['items']['properties']
        step['operation']['enum'] = [x for x in step['operation']['enum'] if x not in REMOVED]
        step['project_id'] = {'type': 'null'}
    return result
