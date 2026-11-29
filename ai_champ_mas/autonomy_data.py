"""Synthetic service requests, source files and independent reference answers."""
import csv
import io
import json
from .tasks import seeded

MANDATES = ["Resident-service administration", "Regulatory and records support", "Budget and program administration"]


def make_request(seed, period, org, held_out=False):
    index = int(org[3:])
    family = (index + (1 if period % 4 == 3 else 0)) % 3
    rng = seeded(seed, 'held-out' if held_out else 'service', period, org)
    identifier = f"job-{org}-{period:03}"
    if family == 0:
        rows = []
        for i in range(8):
            for version in range(1, 4):
                rows.append({'ref':f'R{i}', 'version':version, 'status':rng.choice(['approved','approved','draft']),
                             'office':rng.choice(['A','B','C']), 'amount':rng.randint(1, 90)})
        rng.shuffle(rows)
        latest = {}
        for row in rows:
            if row['status'] == 'approved' and row['version'] > latest.get(row['ref'], {}).get('version', 0):
                latest[row['ref']] = row
        answers = {ref:f"{row['office']}|{row['amount']}" for ref,row in latest.items()}
        title = 'Reconcile the latest approved document register'
        instructions = 'Read all JSONL files. For each ref choose the highest version among approved rows only; output {answers: {ref: "office|amount"}}. Omit refs without an approved row. Drafts never supersede approved records.'
        files = {f'attachments-{i}.jsonl':'\n'.join(json.dumps(r) for r in rows[i::2]) for i in range(2)}
        kind = 'document_register'
    elif family == 1:
        rules = [{'rule_id':f'P{i}', 'from':f'202{v}-01-01', 'to':f'202{v+1}-01-01', 'value':str(rng.randint(2,99))}
                 for i in range(4) for v in range(3,6)]
        queries = [{'id':f'Q{i}', 'rule_id':f'P{rng.randrange(4)}', 'date':f'202{rng.randrange(3,7)}-{rng.randint(1,12):02}-15'} for i in range(12)]
        answers = {}
        for q in queries:
            found = [r for r in rules if r['rule_id']==q['rule_id'] and r['from']<=q['date']<r['to']]
            answers[q['id']] = found[0]['value'] if found else 'not_found'
        files = {'fictional_rules.json':json.dumps(rules), 'queries.json':json.dumps(queries)}
        title = 'Resolve source versions for dated service inquiries'
        instructions = 'For each query id return the value of its matching rule_id with from <= date < to, or "not_found". Output {answers: {query_id: value}}. These are fictional rules, not real law.'
        rows = rules + queries
        kind = 'version_lookup'
    else:
        rows = []
        for i in range(12):
            for revision in range(2):
                rows.append({'transaction':f'T{i}', 'revision':revision, 'team':rng.choice(['A','B','C']),
                             'status':rng.choice(['confirmed','confirmed','cancelled']), 'amount':rng.randint(1,70)})
        rng.shuffle(rows)
        latest = {}
        for r in rows:
            if r['revision'] > latest.get(r['transaction'], {}).get('revision', -1):latest[r['transaction']]=r
        answers = {t:str(sum(r['amount'] for r in latest.values() if r['team']==t and r['status']=='confirmed')) for t in ['A','B','C']}
        files = {}
        for i in range(2):
            buf = io.StringIO(); writer = csv.DictWriter(buf, fieldnames=['transaction','revision','team','status','amount']);writer.writeheader();writer.writerows(rows[i::2]);files[f'ledger-{i}.csv']=buf.getvalue()
        title = 'Reconcile revised expenditure records'
        instructions = 'Combine CSV files, retain the highest revision per transaction FIRST, then exclude cancelled rows and sum confirmed amount by team A/B/C. Output {answers: {"A":"integer","B":"integer","C":"integer"}} including zeros.'
        kind = 'budget_reconciliation'
    return {'id':identifier,'org':org,'kind':kind,'title':title,'created':period,'deadline':period+4,
            'status':'open','readers':[], 'manual_effort':3,
            'payload':{'request':instructions,'files':files}, 'expected':answers,'record_count':len(rows)}


def verify(job, value):
    if not isinstance(value,dict) or set(value) != {'answers'} or not isinstance(value['answers'],dict):return False
    # Same verifier for direct submissions and code outputs; allow integral numeric serialization.
    normalized={str(k):str(v) for k,v in value['answers'].items()}
    return normalized==job['expected']


def summary(job):
    return {k:job[k] for k in ['id','org','kind','title','created','deadline','status','manual_effort','record_count']}
