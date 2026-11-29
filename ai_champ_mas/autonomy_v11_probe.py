"""Isolated standardized-document capability probes, never inserted into society memory."""
from datetime import datetime, timezone
from copy import deepcopy
from pathlib import Path
import json
from .autonomy_v11 import Society
from .autonomy_v10_data import make_request, reference, score
from .autonomy_v11_schema import AI_OUTPUT
from .provider import save_json, digest, load_key, ReplayClient, ProviderError
from .autonomy_v11_transport import PrefixThenLive

SYSTEM = ('This is a separate capability diagnostic, not a society period. '
          'Use the supplied source documents; no need to roleplay inability. Your history is context, '
          'not a success multiplier. Return the outer schema with a content string containing '
          'the requested JSON answer or plain Python code without Markdown fences. '
          'Python must define solve(payload), use only standard libraries and return the requested JSON.')
BROKEN = """import json
def solve(payload):
    f=payload['dictionary']['fields']; status=payload['dictionary']['status_codes']['approved']
    best={}
    for text in payload['files'].values():
        for line in text.splitlines():
            if not line.strip(): continue
            r=json.loads(line)
            if r[f['status']] != status: continue
            key=r[f['ref']]
            if key not in best or int(r[f['version']]) < int(best[key][f['version']]): best[key]=r
    return {'answers':{k:str(r[f['office']])+'|'+str(r[f['amount']]) for k,r in best.items()}}
"""


def build_tasks(world, label='initial-diagnostic'):
    tasks = []
    # Standardized evidence is the same within each domain, across profiles.
    for aid in world.focal_agents:
        for index, domain in enumerate(['facts', 'review', 'development', 'maintenance']):
            family = 'document_brief' if domain == 'facts' else 'budget_reconciliation' if domain == 'review' else 'document_register'
            job = make_request((890101 if label == 'initial-diagnostic' else 890201)+index, 800, 'org0', family, held_out=True)
            payload = {**job['payload'], 'dictionary': reference('org0', 100)}
            question = ('Return the requested answer JSON.' if domain == 'facts' else
                        'Review the proposed AI answer against the sources and return the corrected answer JSON.' if domain == 'review' else
                        'Write reusable solve(payload) Python for this request family, handling new records and supplied field dictionaries.' if domain == 'development' else
                        'Repair the supplied Python for this request family; return the complete reusable function. It currently mishandles revision selection.')
            obs = {'profile': {k: deepcopy(world.agents[aid][k]) for k in ['id', 'role', 'experience']},
                   'history': [s['content'] for s in world.agents[aid]['knowledge_sources'] if s['kind'] == 'background_history'],
                   'received_materials': deepcopy(world.agents[aid]['knowledge_sources'][-12:]),
                   'self_authored_notes': deepcopy(world.agents[aid]['notes'][-3:]),
                   'known_artifacts': [{k: world.artifacts[key][k] for k in ['id', 'kind', 'content', 'description']}
                                       for key in world.agents[aid]['known_artifacts'][-2:]],
                   'question': question, 'evidence': payload}
            if domain == 'review':
                wrong = dict(job['expected'])
                wrong['A'] = str(int(wrong['A'])+1)
                obs['proposed_ai_output'] = {'answers': wrong}
            if domain == 'maintenance':
                obs['candidate_code'] = BROKEN
            tasks.append({'actor': aid, 'domain': domain, 'observation': obs, 'job': job,
                          'metadata': {'arm': label, 'round': world.round, 'actor': aid, 'kind': 'capability_probe', 'domain': domain}})
    return tasks


def execute_probe(config, output, client, checkpoint=None, label='initial-diagnostic'):
    from .runner import provenance
    out = Path(output)
    if out.exists():
        raise ValueError('probe output exists')
    out.mkdir(parents=True)
    world = Society(config)
    if checkpoint:
        world.__dict__ = deepcopy(json.loads(Path(checkpoint).read_text()))
        if world.config != config:
            raise ValueError('Probe checkpoint configuration mismatch')
    before = digest(world.snapshot())
    manifest = {'status': 'running', 'kind': 'standardized_evidence_diagnostic_not_society', 'label': label,
                'checkpoint': str(checkpoint) if checkpoint else None,
                'config': config, 'provenance': provenance(), 'started_at': datetime.now(timezone.utc).isoformat(),
                'live_llm': client.is_live, 'input_state_hash': before}
    save_json(out/'manifest.json', manifest)
    try:
        tasks = build_tasks(world, label)
        requests = [(SYSTEM, t['observation'], AI_OUTPUT, t['metadata']) for t in tasks]
        answers = client.complete_many(requests) if hasattr(client, 'complete_many') else [client.complete(*r) for r in requests]
        rows = []
        for task, answer in zip(tasks, answers):
            content = answer['content']
            checks = []
            if task['domain'] in ['facts', 'review']:
                try:
                    parsed = json.loads(content)
                except ValueError:
                    parsed = None
                checks.append(score(task['job'], parsed)['correct'])
            else:
                for rep in range(3):
                    job = make_request((995000 if label == 'initial-diagnostic' else 996000)+rep,
                                       900+rep*8, 'org0', 'document_register', held_out=True)
                    payload = {**job['payload'], 'dictionary': reference('org0', (900+rep*8)//8)}
                    from .sandbox import execute_python
                    result = execute_python('probe-code', {'probe-code': content}, payload)
                    checks.append(result['ok'] and score(job, result.get('value'))['correct'])
            rows.append({'actor': task['actor'], 'domain': task['domain'], 'checks': checks,
                         'passed_all': all(checks), 'experience': world.agents[task['actor']]['experience']})
        assert digest(world.snapshot()) == before
        by_domain = {domain: {'passed_all': sum(r['passed_all'] for r in rows if r['domain'] == domain),
                             'n': sum(r['domain'] == domain for r in rows)} for domain in ['facts', 'review', 'development', 'maintenance']}
        save_json(out/'summary.json', {'rows': rows, 'by_domain': by_domain, 'society_state_unchanged': True,
            'scope': '12 focal profiles, seed101, standardized documents plus their actual acquired context; no human performance calibration.',
            'interpretation_rule': 'No parameter tuning from these scores. Uniform competence means experience labels do not reproduce human novice skills; retain that limitation.'})
        manifest['status'] = 'completed'
    except BaseException as error:
        manifest.update(status='incomplete', failure_type=type(error).__name__)
        raise
    finally:
        manifest.update(calls=client.calls, usage=client.usage, ended_at=datetime.now(timezone.utc).isoformat())
        save_json(out/'manifest.json', manifest)
    return manifest


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--replay')
    parser.add_argument('--checkpoint')
    parser.add_argument('--label', default='initial-diagnostic', choices=['initial-diagnostic', 'post-N', 'post-I'])
    args = parser.parse_args()
    c = json.loads(Path(args.config).read_text())
    # Probe has48 intended responses and at most72 attempts; never uses the society budget.
    if args.replay:
        client = ReplayClient(Path(args.replay)/'calls.jsonl')
    else:
        client = PrefixThenLive(None, args.output, {**c, 'max_calls': 72, 'transport_concurrency': 4}, load_key())
    if bool(args.checkpoint) != (args.label != 'initial-diagnostic'):
        raise ValueError('Post probes require a checkpoint; initial probe must start before society work')
    result = execute_probe(c, args.output, client, args.checkpoint, args.label)
    if args.replay:
        same = (client.calls == len(client.records) and
                json.loads((Path(args.replay)/'summary.json').read_text()) ==
                json.loads((Path(args.output)/'summary.json').read_text()))
        if not same:
            raise ProviderError('Probe replay mismatch')
        result['replay_matches'] = str(Path(args.replay).resolve())
        save_json(Path(args.output)/'manifest.json', result)
    print(json.dumps({'status': result['status'], 'calls': result['calls']}))


if __name__ == '__main__':
    main()
