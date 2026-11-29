"""Versioned source formats with independently available reference documentation."""
from copy import deepcopy
import csv
import io
import json
from .autonomy_data import make_request as base_request, verify
from .tasks import seeded

FIELDS = ['ref','version','status','office','amount','rule_id','from','to','value',
          'id','date','transaction','revision','team']


def reference(org, version):
    rng = seeded(719, org, version, 'reference')
    names = list(range(len(FIELDS))); rng.shuffle(names)
    codes = rng.sample(range(10, 99), 4)
    return {'id': f'ref-{org}-v{version}', 'org': org, 'version': version,
            'title': 'Local record dictionary and status codes',
            'fields': {key: f'f{number:02}' for key, number in zip(FIELDS, names)},
            'status_codes': dict(zip(['approved','draft','confirmed','cancelled'],map(str,codes))),
            'note': 'Map canonical concepts to stored field names. This is a format reference, not an answer key. It can be read independently or shared by a colleague.'}


def make_request(seed, period, org, held_out=False, change_periods=8, family=None):
    source_org = f'org{["document_register","version_lookup","budget_reconciliation"].index(family)}' if family else org
    source_period = period - (period % 4 == 3) if family else period
    job = deepcopy(base_request(seed, source_period, source_org, held_out))
    job.update(org=org, id=f'job-{org}-{period:03}', created=period, deadline=period+4)
    version = max(0, period // change_periods)
    ref = reference(org, version)
    def transform(row):
        return {ref['fields'][k]: ref['status_codes'].get(str(v),v) if k=='status' else v for k,v in row.items()}
    files = {}
    for name, text in job['payload']['files'].items():
        if name.endswith('.jsonl'):
            files[name] = '\n'.join(json.dumps(transform(json.loads(line))) for line in text.splitlines())
        elif name.endswith('.json'):
            files[name] = json.dumps([transform(row) for row in json.loads(text)])
        else:
            rows = [transform(row) for row in csv.DictReader(io.StringIO(text))]
            buf = io.StringIO(); writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows); files[name] = buf.getvalue()
    job['reference_id'] = ref['id']
    job['payload'] = {'request': job['payload']['request'] +
        ' Canonical field concepts in this requirement are encoded in the files. Consult the named local reference to interpret stored columns and status codes.',
        'reference_id': ref['id'], 'files': files}
    return job
