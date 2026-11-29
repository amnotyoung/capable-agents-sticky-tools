"""Exact-prefix continuation of the 19 holdout pairs stopped by credit exhaustion.

On 2026-10-14 the frozen matrix runner kept starting pairs after the provider
credit ran out. Each holdout pair sent its first 14 shared-phase requests and
stopped on HTTP 429 (credit_balance_exhausted); 46 valid answers were saved and
no events were written. This script continues those pairs from the saved
answers with the frozen runtime (model, prompts, configs, transport, retry
limits, shared USD 400 ledger). It never changes ai_champ_mas/ or the original
folders.

    python3 scripts/run_v12_holdout.py --verify-only   # zero API calls
    python3 scripts/run_v12_holdout.py --run           # paid; explicit approval only

Outputs go to runs/autonomy-v12-<V>-seed<S>-resume1, the directory name the
frozen funnel analysis already prefers. After each pair: the frozen replay;
if it mismatches, the separately labelled recorded-tool replay is also run
(before compaction, while calls.jsonl exists). Replay outcomes are recorded,
never relabelled.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from ai_champ_mas.provider import canonical, digest, load_key, save_json, ProviderError
from ai_champ_mas.autonomy_v12_runner import execute, replay, validate_config
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.autonomy_v12_budget import Budget
from recover_v12_pairs import attempts, frozen_check, preservation_hashes, read
from run_v12_matrix import compact

TARGETS = [f'A-seed{s}' for s in (4106, 4107, 4108)] + \
          [f'{v}-seed{s}' for v in 'BCDE' for s in (4105, 4106, 4107, 4108)]
VERIFICATION = ROOT / 'research/v12_holdout_prefix_verification_2026-11-11.json'
REGISTRY = ROOT / 'runs/v12_holdout_registry.json'
MIN_FREE_BYTES = 12 * 1024**3
STOP_SIGNALS = ('API HTTP 429', 'budget exhausted', 'Disk guard')


def source_dir(label, root=ROOT):
    return root / f'runs/autonomy-v12-{label}'


def unresolved_429(rows):
    """Every unanswered request must have stopped on credit exhaustion within its retry limit."""
    grouped = defaultdict(list)
    for row in rows.values():
        grouped[canonical(row['metadata'])].append(row)
    unresolved = []
    for group in grouped.values():
        if any('parsed' in r for r in group):
            continue
        group.sort(key=lambda r: int(r['call']))
        last = group[-1]
        if last.get('status') != 'http_error' or last.get('http_status') != 429:
            raise ValueError('Unresolved response is not an HTTP429 credit stop')
        if len(group) >= 4 or sum(r.get('status') == 'transport_error' for r in group) >= 3 \
                or sum(r.get('status') == 'invalid_response' for r in group) >= 2:
            raise ValueError('Original per-request retry limit exhausted')
        unresolved.append({'metadata': last['metadata'], 'prior_attempts': len(group),
                           'error_code': last.get('error_code')})
    if not unresolved:
        raise ValueError('No unresolved HTTP429 request to resume')
    return unresolved


def verify_prefix(source, out, budget):
    """Rebuild the stopped state offline from the saved answers; zero network."""
    source, out = Path(source), Path(out)
    m = read(source / 'manifest.json')
    c = validate_config(m['config'])
    if m['status'] != 'incomplete':
        raise ValueError('Incomplete source required')
    if (source / 'shared' / 'events.jsonl').exists() or (source / 'N').exists() or (source / 'I').exists():
        raise ValueError('Holdout source unexpectedly contains behavioural events')
    rows = attempts(source)
    unresolved = unresolved_429(rows)
    before = preservation_hashes(source)
    client = PrefixThenLive(source, out, c, '', network_enabled=False, budget=budget)
    client.is_live = False
    try:
        execute(c, out, client, progress=None)
    except ProviderError as error:
        if str(error) != 'prefix verified; network deliberately disabled':
            raise
    else:
        raise AssertionError('Expected stop at first unresolved request')
    if client.calls != client.prior_attempts or client.position != len(client.cache):
        raise AssertionError('Prefix did not consume exactly the saved successful requests')
    states = {}
    for path in sorted(source.glob('incomplete-*.json')):
        other = out / path.name
        if not other.exists() or digest(read(path)) != digest(read(other)):
            raise AssertionError('Incomplete world state differs: ' + path.name)
        states[path.name] = digest(read(path))
    if not states:
        raise AssertionError('No preserved incomplete world states')
    if before != preservation_hashes(source):
        raise AssertionError('Source files changed during verification')
    return {'source': str(source.resolve()), 'saved_attempts': len(rows),
            'reused_successful_responses': client.position, 'new_api_calls': 0,
            'all_saved_inputs_and_schemas_match': True, 'incomplete_state_hashes': states,
            'unresolved': unresolved, 'source_files_sha256': before, 'source_files_unchanged': True}


def on_ac_power():
    text = subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True).stdout
    return "AC Power" in text, text.strip()


def run_pair(label, budget, key, progress=print):
    source = source_dir(label)
    out = Path(str(source) + '-resume1')
    m = read(source / 'manifest.json')
    c = validate_config(m['config'])
    client = PrefixThenLive(source, out, c, key, budget=budget)
    lineage = {'source': str(source.resolve()), 'prior_api_attempts': client.prior_attempts,
               'reused_completed_responses': len(client.cache),
               'operational_note': 'research/v12_holdout_execution_note_2026-11-11.json'}
    before = preservation_hashes(source)
    try:
        result = execute(c, out, client, lambda line: progress(f'[{label}] {line}'))
    finally:
        path = out / 'manifest.json'
        if path.exists():
            saved = read(path); saved['resume'] = lineage; save_json(path, saved)
        assert before == preservation_hashes(source), 'Original evidence modified'
    row = {'label': label, 'variant': c['variant'], 'seed': c['seed'], 'directory': str(out),
           'calls': result['calls'], 'final_state_hashes': result['final_state_hashes']}
    try:
        replay(out, Path(str(out) + '-replay'), progress=None)
        row['frozen_replay'] = 'match'
    except ProviderError as error:
        if str(error) != 'Replay mismatch':
            raise
        row['frozen_replay'] = 'mismatch'
        from replay_v12_recorded_tools import replay as recorded_replay
        try:
            recorded_replay(out, Path(str(out) + '-replay-recorded-tools'))
            row['recorded_tool_replay'] = 'match'
        except ProviderError:
            row['recorded_tool_replay'] = 'mismatch'
    compact(out)
    row['status'] = 'completed'
    return row


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify-only', action='store_true')
    mode.add_argument('--run', action='store_true')
    args = parser.parse_args()
    frozen = frozen_check()
    budget = Budget(ROOT / 'runs/v12-budget.sqlite', cap=frozen['budget_usd'])
    for label in TARGETS:
        m = read(source_dir(label) / 'manifest.json')
        if m['provenance']['source_hashes'] != frozen['source_hashes']:
            raise ValueError('Source provenance mismatch: ' + label)
        if validate_config(m['config']) not in frozen['configurations']:
            raise ValueError('Config not in frozen matrix: ' + label)
    if args.verify_only:
        checks = []
        for label in TARGETS:
            out = ROOT / f'runs/v12-holdout-prefix-check-{label}'
            checks.append({'label': label, **verify_prefix(source_dir(label), out, budget)})
            print(label, checks[-1]['reused_successful_responses'], 'saved responses verified; zero API calls', flush=True)
        save_json(VERIFICATION, {'as_of': '2026-11-11', 'status': 'all_holdout_prefixes_verified',
                                 'new_model_api_calls': 0, 'pairs': len(checks),
                                 'saved_attempts': sum(c['saved_attempts'] for c in checks),
                                 'reused_successful_responses': sum(c['reused_successful_responses'] for c in checks),
                                 'checks': checks})
        return
    # Paid continuation.
    checks = {c['label']: c for c in read(VERIFICATION)['checks']}
    assert sorted(checks) == sorted(TARGETS), 'Prefix verification incomplete'
    for label in TARGETS:
        assert checks[label]['source_files_sha256'] == preservation_hashes(source_dir(label)), label
        assert not Path(str(source_dir(label)) + '-resume1').exists(), 'Output exists: ' + label
    if REGISTRY.exists():
        raise ValueError('Holdout registry exists; inspect before continuing')
    ac, power = on_ac_power()
    if not ac:
        raise RuntimeError('Not on AC power; caffeinate -s cannot prevent sleep. No request sent.')
    import shutil
    if shutil.disk_usage(ROOT).free < MIN_FREE_BYTES:
        raise RuntimeError('Less than 12 GiB free; no request sent')
    key = load_key(ROOT / '.env')
    assert key, 'API key unavailable'
    caffeinate = subprocess.Popen(['/usr/bin/caffeinate', '-i', '-s', '-w', str(os.getpid())])
    lock = threading.Lock()
    halt = threading.Event()

    def guarded(label):
        # On 2026-10-14 queued pairs kept starting after credit ran out and each
        # spent one attempt of its 14 first requests. Stop launching instead.
        if halt.is_set():
            raise RuntimeError('Not started: an earlier pair hit a credit or budget stop')
        try:
            return run_pair(label, budget, key, lambda s: print(s, flush=True))
        except Exception as error:
            if any(t in str(error) for t in STOP_SIGNALS):
                halt.set()
            raise
    state ={'status': 'running', 'pid': os.getpid(), 'caffeinate_pid': caffeinate.pid,
             'started_at': datetime.now(timezone.utc).isoformat(), 'power': power,
             'targets': TARGETS, 'parallel_pairs': frozen['parallel_pairs'],
             'transport_workers_per_pair': 'frozen config transport_concurrency',
             'completed': [], 'failures': [], 'budget_at_start': budget.status()}
    save_json(REGISTRY, state)
    try:
        with ThreadPoolExecutor(max_workers=frozen['parallel_pairs']) as pool:
            futures = {pool.submit(guarded, label): label for label in TARGETS}
            for future in as_completed(futures):
                label = futures[future]
                with lock:
                    try:
                        state['completed'].append(future.result())
                    except Exception as error:
                        state['failures'].append({'label': label, 'type': type(error).__name__,
                                                  'message': str(error)[:240]})
                        print(f'[{label}] INCOMPLETE {type(error).__name__}: {error}', flush=True)
                    state['budget'] = budget.status()
                    state['updated_at'] = datetime.now(timezone.utc).isoformat()
                    save_json(REGISTRY, state)
        state['status'] = 'completed_pending_audit' if len(state['completed']) == len(TARGETS) else 'incomplete'
    finally:
        state['budget'] = budget.status()
        state['ended_at'] = datetime.now(timezone.utc).isoformat()
        save_json(REGISTRY, state)
        caffeinate.terminate()
    if state['failures']:
        raise RuntimeError('Incomplete cells retained; no behavioural resampling')


if __name__ == '__main__':
    main()
