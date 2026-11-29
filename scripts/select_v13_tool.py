"""Select the v0.13 injected tool by the rule fixed in the design draft. No model/API call.

Rule: among Python artifacts authored by external mentors in the v0.12 discovery
societies (A 4101-4105, B-E 4101-4104, arms N and I), self-contained (no
parents), ordered by (creation post period, variant, seed, arm, artifact id),
take the first that passes every held-out case of FAMILY at the injection
period for every designated recipient of all 24 v0.13 blocks. For families
that need a reference dictionary, the recipient is given its organization's
current dictionary for this check only (tool correctness, not access).

    python3 scripts/select_v13_tool.py --family document_register --output <file>
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas_v13.society import Society, python_hash
from ai_champ_mas.provider import save_json
from ai_champ_mas.autonomy_v10 import reference

DISCOVERY = [('A', s) for s in range(4101, 4106)] + [(v, s) for v in 'BCDE' for s in range(4101, 4105)]
SEEDS = range(4201, 4225)
INJECTION_POST_PERIOD = 4


def read_json(path, tries=30):
    for attempt in range(tries):
        try:
            return json.loads(Path(path).read_text())
        except (OSError, TimeoutError) as error:
            print('retry', path, error, file=sys.stderr, flush=True)
            time.sleep(20)
    raise SystemExit('cannot read ' + str(path))


def snapshot_for(variant, seed, arm):
    base = ROOT / f'runs/autonomy-v12-{variant}-seed{seed}'
    for folder in [Path(str(base) + '-resume1'), base]:
        for name in [f'{arm}/checkpoint.json', f'incomplete-{arm}.json']:
            if (folder / name).exists():
                return folder / name
    return None


def candidates():
    found = {}
    for variant, seed in DISCOVERY:
        for arm in 'NI':
            path = snapshot_for(variant, seed, arm)
            if path is None:
                continue
            state = read_json(path)
            post_start = state['post_start']
            for key, art in state['artifacts'].items():
                if art['kind'] != 'python' or not art['owner'].startswith('mentor-') or art.get('parents'):
                    continue
                h = python_hash(art['content'])
                row = {'source': {'variant': variant, 'seed': seed, 'arm': arm, 'artifact_id': key,
                                  'owner': art['owner'], 'created_round': art['created'],
                                  'created_post_period': art['created'] - post_start + 1 if post_start is not None else None,
                                  'file': str(path.relative_to(ROOT))},
                       'content': art['content'], 'content_hash': h,
                       'record': {k: v for k, v in art.items() if k not in ('content', 'tests')}}
                order = (row['source']['created_post_period'] if row['source']['created_post_period'] is not None else -99,
                         variant, seed, arm, key)
                if h not in found or order < found[h][0]:
                    found[h] = (order, row)
            del state
            print('read', variant, seed, arm, flush=True)
    return [row for _, row in sorted(found.values(), key=lambda x: x[0])]


def base_config(seed):
    template = json.loads((ROOT / 'configs/autonomy_v12_A_seed4101.json').read_text())
    return {**template, 'seed': seed, 'task_rotation': (seed - 4201) % 4, 'post_rounds': 28}


def validate(row, family):
    results = []
    for seed in SEEDS:
        world = Society(base_config(seed))
        post_start = world.round + 1 + world.config['pre_rounds']
        world.round = post_start + INJECTION_POST_PERIOD - 1
        world.post_start = post_start
        world.execution_slots = {org: world.config['execution_slots_per_org'] for org in world.organizations}
        key = 'artifact-' + row['content_hash'][:16] + '-mentor-0'
        world.artifacts[key] = {**deepcopy(row['record']), 'id': key, 'owner': 'mentor-0', 'org': 'external0',
                                'kind': 'python', 'content': row['content'], 'content_hash': row['content_hash'],
                                'parents': [], 'tests': [], 'created': world.round}
        for recipient in world.designated:
            w = deepcopy(world)
            a = w.agents[recipient]
            a['known_artifacts'].append(key)
            a['prepared_artifacts'].append(key)
            a['sandbox_ready_at'] = 0
            if family != 'document_brief':
                rid = reference(a['org'], max(0, w.round // w.config['reference_change_periods']))['id']
                w.references.setdefault(rid, reference(a['org'], max(0, w.round // w.config['reference_change_periods'])))
                w.acquire_reference(recipient, rid, 'v13_tool_check_only')
            try:
                entry = w.test_cases(recipient, key, family)
                results.append({'seed': seed, 'recipient': recipient, 'passed': entry['passed'], 'total': entry['total']})
            except Exception as error:
                results.append({'seed': seed, 'recipient': recipient, 'passed': 0, 'total': 2, 'error': str(error)[:160]})
            if results[-1]['passed'] != results[-1]['total']:
                return False, results
    return True, results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--family', required=True, choices=['document_brief', 'document_register', 'version_lookup', 'budget_reconciliation'])
    args = parser.parse_args()
    rows = candidates()
    print('candidates', len(rows), flush=True)
    examined = []
    for row in rows:
        ok, results = validate(row, args.family)
        examined.append({**row['source'], 'content_hash': row['content_hash'], 'passed_all': ok,
                         'cases_run': sum(r['total'] for r in results), 'first_failure': None if ok else results[-1]})
        print('candidate', row['source']['variant'], row['source']['seed'], row['source']['arm'],
              row['source']['created_post_period'], 'pass' if ok else 'fail', flush=True)
        if ok:
            save_json(Path(args.output), {
                'as_of': '2026-11-11', 'kind': 'v13_injected_tool', 'new_model_api_calls': 0,
                'selection_rule': __doc__.split('\n\n')[1].replace('\n', ' '),
                'source': row['source'], 'content_hash': row['content_hash'], 'content': row['content'],
                'record': row['record'],
                'family': args.family,
                'validation': {'blocks': len(SEEDS), 'recipients': len(results),
                               'cases': sum(r['total'] for r in results), 'passed': sum(r['passed'] for r in results),
                               'injection_post_period': INJECTION_POST_PERIOD, 'details': results},
                'candidates_total': len(rows), 'candidates_examined': examined})
            return
    save_json(Path(args.output).with_suffix('.failed.json'), {'candidates_total': len(rows), 'examined': examined})
    raise SystemExit('No candidate satisfied the rule')


if __name__ == '__main__':
    main()
