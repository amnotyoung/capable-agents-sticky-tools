from copy import deepcopy
from .schema import obj, array, string
from .autonomy_schema import STEP as V05_STEP

STEP = deepcopy(V05_STEP)
STEP['properties']['operation']['enum'] += ['claim_job', 'release_job', 'contribute_demo']
STEP['properties']['description'] = string(600)
STEP['properties']['knowledge_sources'] = array(string(120), 4)
STEP['required'] += ['description', 'knowledge_sources']
PLAN = obj({
    'project_state': obj({k: string(400) for k in
        ['problem', 'objective', 'working_hypothesis', 'next_checkpoint', 'collaboration_needs']}),
    'plan': array(STEP, 6),
    'scheduled_contribution': obj({'choice': {'type': 'string', 'enum': ['provide', 'decline', 'none']},
                                  'content': string(2400), 'artifact_ids': array(string(120), 3)}),
    'brief_reason': string(400), 'memory_note': string(500)})
