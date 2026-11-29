"""Recurring source series with full independent inputs and independently checked answers."""
from copy import deepcopy
import csv
import io
import json
from .autonomy_data import make_request as plain_request
from .autonomy_v09_data import FAMILIES, MISSIONS, score
from .autonomy_v07_data import reference
from .tasks import seeded


def encode_rows(rows, ref):
    return [{ref['fields'][k]: ref['status_codes'].get(str(v), v) if k == 'status' else v
             for k, v in row.items()} for row in rows]


def make_request(seed, period, org, family, extra=0, held_out=False,
                 change_periods=8, recurrence_span=4, rotation=0):
    # Every four periods each family returns. A span of one removes continuing
    # source content without changing arrival counts or the family schedule.
    org_index = int(org[3:]) if org.startswith('org') else int(org[-1])
    occurrence = ((period + org_index + rotation) // 4) * 2 + extra
    epoch, revision = divmod(occurrence, recurrence_span)
    series = f'{org}-{family}-{epoch}'
    namespace = 'held-out' if held_out else 'live-series'
    base_seed = seeded(seed, org, family, epoch, namespace).randrange(10**9)
    ref = reference(org, max(0, period // change_periods))
    if family == 'document_brief':
        rng = seeded(base_seed, 'memos')
        rows, answers = [], {}
        for number in range(4):
            for rev in [1, 2, 3]:
                state = 'draft' if rev == 3 else 'approved'
                lead = rng.choice(['Operations', 'Records', 'Finance'])
                day = rng.randint(1, 20) + (revision if number == 0 and rev == 2 else 0)
                due = f'2027-{rng.randint(1,12):02}-{day:02}'
                source = f'M{number}-{rev}'
                rows.append(f'[{source}] Project P{number}; revision {rev}; status {state}. '
                            f'The responsible team is {lead}. The due date is {due}.')
                if state == 'approved':
                    answers[f'P{number}'] = f'{due}|{lead}|{source}'
        rng.shuffle(rows)
        files = {'briefing-notes.txt': '\n'.join(rows)}
        title = 'Prepare a source-grounded status brief'
        request = ('For every project P0 through P3, select the highest-revision APPROVED memo; '
                   'drafts do not supersede approved memos. Return {answers: {project: "due_date|team|memo_id"}}. '
                   'This is structured source extraction, not free-form writing. These notes need no dictionary.')
        count = len(rows)
    else:
        index = FAMILIES.index(family)
        original = plain_request(base_seed, 0, f'org{index}', held_out)
        request, title = original['payload']['request'], original['title']
        rows = []
        if family == 'document_register':
            for text in original['payload']['files'].values():
                rows.extend(json.loads(line) for line in text.splitlines())
            for row in rows:
                if row['ref'] == 'R0':
                    row['amount'] += revision
            latest = {}
            for row in rows:
                if row['status'] == 'approved' and row['version'] > latest.get(row['ref'], {}).get('version', 0):
                    latest[row['ref']] = row
            answers = {k: f"{v['office']}|{v['amount']}" for k, v in latest.items()}
            encoded = encode_rows(rows, ref)
            files = {f'attachments-{n}.jsonl': '\n'.join(json.dumps(r) for r in encoded[n::2]) for n in range(2)}
        elif family == 'version_lookup':
            rules = json.loads(original['payload']['files']['fictional_rules.json'])
            queries = json.loads(original['payload']['files']['queries.json'])
            for rule in rules:
                if rule['rule_id'] == 'P0':
                    rule['value'] = str(int(rule['value']) + revision)
            queries[0].update(rule_id='P0', date='2024-06-15')
            answers = {}
            for q in queries:
                matches = [r for r in rules if r['rule_id'] == q['rule_id'] and r['from'] <= q['date'] < r['to']]
                answers[q['id']] = matches[0]['value'] if matches else 'not_found'
            files = {'fictional_rules.json': json.dumps(encode_rows(rules, ref)),
                     'queries.json': json.dumps(encode_rows(queries, ref))}
            rows = rules + queries
        else:
            for text in original['payload']['files'].values():
                rows.extend({**r, 'revision': int(r['revision']), 'amount': int(r['amount'])}
                            for r in csv.DictReader(io.StringIO(text)))
            for row in rows:
                if row['transaction'] == 'T0':
                    row['amount'] += revision
            latest = {}
            for row in rows:
                if row['revision'] > latest.get(row['transaction'], {}).get('revision', -1):
                    latest[row['transaction']] = row
            answers = {team: str(sum(r['amount'] for r in latest.values()
                         if r['team'] == team and r['status'] == 'confirmed')) for team in ['A', 'B', 'C']}
            encoded = encode_rows(rows, ref)
            files = {}
            for n in range(2):
                out = io.StringIO()
                writer = csv.DictWriter(out, fieldnames=list(encoded[0]))
                writer.writeheader(); writer.writerows(encoded[n::2])
                files[f'ledger-{n}.csv'] = out.getvalue()
        count = len(rows)
        request += ' Canonical fields and status codes are encoded. Consult the named local format reference.'
    return {'id': f'job-{org}-{period:03}' + (f'-extra{extra}' if extra else ''),
            'org': org, 'kind': family, 'title': title, 'created': period, 'deadline': period+4,
            'status': 'open', 'readers': [], 'manual_effort': 3, 'record_count': count,
            'reference_id': ref['id'], 'series_id': series, 'series_revision': revision,
            'payload': {'request': request, 'reference_id': ref['id'], 'files': files,
                        'source_series': {'id': series, 'revision': revision,
                            'complete_inputs_provided': True, 'prior_result_may_be_stale': True}},
            'expected': answers}
