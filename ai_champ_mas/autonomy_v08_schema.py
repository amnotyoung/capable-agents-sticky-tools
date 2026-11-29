from copy import deepcopy
from .autonomy_v07_schema import PLAN as PREVIOUS
PLAN=deepcopy(PREVIOUS)
PLAN['properties']['plan']['items']['properties']['operation']['enum'] += [
    'prepare_artifact','revise_artifact','open_issue','respond_issue',
    'open_work_item','update_work_item','stage_service_revision']
