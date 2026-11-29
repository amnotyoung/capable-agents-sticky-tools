"""Four synthetic recurring families; independent references and answer checks."""
from .autonomy_v07_data import make_request as previous_request, reference
from .tasks import seeded

FAMILIES = ['document_register', 'version_lookup', 'budget_reconciliation', 'document_brief']
MISSIONS = ['Resident-service administration', 'Regulatory and records support', 'Budget and program administration']


def make_request(seed, period, org, family, held_out=False, change_periods=8):
    if family != 'document_brief':
        return previous_request(seed, period, org, held_out, change_periods, family)
    rng = seeded(seed, period, org, 'brief-test' if held_out else 'brief')
    memos, expected = [], {}
    for number in range(4):
        project = f'P{number}'
        for rev in [1, 2, 3]:
            state = 'draft' if rev == 3 else 'approved'
            lead = rng.choice(['Operations', 'Records', 'Finance'])
            due = f'2027-{rng.randint(1,12):02}-{rng.randint(1,28):02}'
            source = f'M{number}-{rev}'
            memos.append(f'[{source}] Project {project}; revision {rev}; status {state}. '
                         f'The responsible team is {lead}. The due date is {due}.')
            if state == 'approved':
                expected[project] = f'{due}|{lead}|{source}'
    rng.shuffle(memos)
    rid = reference(org, max(0, period // change_periods))['id']
    return {'id': f'job-{org}-{period:03}', 'org': org, 'created': period, 'deadline': period+4,
            'kind': family, 'title': 'Prepare a source-grounded status brief',
            'status': 'open', 'readers': [], 'manual_effort': 3, 'record_count': len(memos),
            'reference_id': rid,
            'payload': {'request': 'For every project P0 through P3, select the highest-revision APPROVED memo; '
                        'drafts do not supersede approved memos. Return {answers: {project: "due_date|team|memo_id"}}. '
                        'This is a structured source-grounded brief, not a free-text writing-quality test. '
                        'These plain-language notes need no encoded-field dictionary.',
                        'reference_id': rid, 'files': {'briefing-notes.txt': '\n'.join(memos)}},
            'expected': expected}


def score(job, value):
    answers = value.get('answers') if isinstance(value, dict) else None
    shape = isinstance(answers, dict) and set(value) == {'answers'}
    normalized = {str(k): str(v) for k, v in answers.items()} if isinstance(answers, dict) else {}
    correct_items = sum(normalized.get(k) == v for k, v in job['expected'].items())
    return {'correct': shape and normalized == job['expected'],
            'correct_items': correct_items, 'expected_items': len(job['expected']),
            'extra_items': len(set(normalized)-set(job['expected'])),
            'output_shape_valid': shape}

