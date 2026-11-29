"""Run the frozen v0.13 design. Every mode except --check sends paid model requests.

    python3 scripts/run_v13_matrix.py --check    # freeze, config, power, disk checks; zero API calls
    python3 scripts/run_v13_matrix.py --smoke    # one excluded block (seed 4200, 6 post periods)
    python3 scripts/run_v13_matrix.py --matrix   # the 24 frozen blocks, once

Outputs: runs/autonomy-v13-seed<S>; smoke: runs/autonomy-v13-smoke-seed4200.
Each block is replayed from its saved answers before compaction. A 429,
budget or disk stop prevents any further block from starting.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from ai_champ_mas.provider import digest, load_key, save_json
from ai_champ_mas.autonomy_v12_budget import Budget
from ai_champ_mas_v13.runner import validate_config, run_live, replay, MATRIX_SEEDS, SMOKE_SEED
from run_v12_matrix import compact

FREEZE = ROOT / 'research/v13_frozen_protocol_2026-11-11.json'
STOP_SIGNALS = ('API HTTP 429', 'budget exhausted', 'Disk guard')
MIN_FREE_BYTES = 12 * 1024**3


def frozen_check():
    frozen = json.loads(FREEZE.read_text())
    for p, h in {**frozen['source_hashes'], **frozen['script_hashes']}.items():
        if digest((ROOT / p).read_text()) != h:
            raise ValueError('Frozen v0.13 source changed: ' + p)
    for c in frozen['configurations'] + [frozen['smoke_configuration']]:
        validate_config(c)
        if digest(json.loads((ROOT / f"configs/autonomy_v13_seed{c['seed']}.json").read_text())) != digest(c):
            raise ValueError('Config file differs from freeze: ' + str(c['seed']))
    return frozen


def on_ac_power():
    text = subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True).stdout
    return 'AC Power' in text, text.strip()


def folder(seed, smoke=False):
    return ROOT / f"runs/autonomy-v13-{'smoke-' if smoke else ''}seed{seed}"


def run_block(c, budget, key, smoke):
    out = folder(c['seed'], smoke)
    result = run_live(c, out, key, budget, lambda line: print(f"[{c['seed']}] {line}", flush=True))
    restored = replay(out, Path(str(out) + '-replay'))
    assert restored['final_state_hashes'] == result['final_state_hashes']
    compact(out)
    return {'seed': c['seed'], 'calls': result['calls'], 'status': 'completed_and_replayed', 'directory': str(out)}


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ['--check', '--smoke', '--matrix']:
        mode.add_argument(flag, action='store_true')
    args = parser.parse_args()
    frozen = frozen_check()
    smoke = args.smoke
    configs = [frozen['smoke_configuration']] if smoke else frozen['configurations']
    ac, power = on_ac_power()
    free = shutil.disk_usage(ROOT).free
    existing = [str(folder(c['seed'], smoke)) for c in configs if folder(c['seed'], smoke).exists()]
    registry = ROOT / f"runs/v13_{'smoke' if smoke else 'matrix'}_registry.json"
    if args.check:
        budget = Budget(ROOT / 'runs/v13-budget.sqlite', cap=frozen['budget_usd'], attempt_cap=frozen['maximum_attempts'])
        print(json.dumps({'frozen_sources_ok': True, 'configurations': len(frozen['configurations']),
                          'ac_power': ac, 'free_gib': round(free / 1024**3, 1),
                          'existing_outputs': existing, 'budget': budget.status(),
                          'api_key_present': bool(load_key(ROOT / '.env'))}, indent=1))
        return
    if existing or registry.exists():
        raise ValueError('Outputs or registry exist; inspect before any new request')
    if not ac:
        raise RuntimeError('Not on AC power; caffeinate -s cannot prevent sleep. No request sent.')
    if free < MIN_FREE_BYTES:
        raise RuntimeError('Less than 12 GiB free; no request sent')
    key = load_key(ROOT / '.env')
    assert key, 'API key unavailable'
    budget = Budget(ROOT / 'runs/v13-budget.sqlite', cap=frozen['budget_usd'], attempt_cap=frozen['maximum_attempts'])
    caffeinate = subprocess.Popen(['/usr/bin/caffeinate', '-i', '-s', '-w', str(os.getpid())])
    halt, lock = threading.Event(), threading.Lock()

    def guarded(c):
        if halt.is_set():
            raise RuntimeError('Not started: an earlier block hit a credit, budget or disk stop')
        try:
            return run_block(c, budget, key, smoke)
        except Exception as error:
            if any(t in str(error) for t in STOP_SIGNALS):
                halt.set()
            raise
    state = {'status': 'running', 'mode': 'smoke' if smoke else 'matrix', 'pid': os.getpid(),
             'started_at': datetime.now(timezone.utc).isoformat(), 'power': power,
             'parallel_blocks': frozen['parallel_blocks'], 'completed': [], 'failures': [],
             'budget_at_start': budget.status()}
    save_json(registry, state)
    try:
        with ThreadPoolExecutor(max_workers=frozen['parallel_blocks']) as pool:
            futures = {pool.submit(guarded, c): c for c in configs}
            for future in as_completed(futures):
                c = futures[future]
                with lock:
                    try:
                        state['completed'].append(future.result())
                    except Exception as error:
                        state['failures'].append({'seed': c['seed'], 'type': type(error).__name__,
                                                  'message': str(error)[:240]})
                        print(f"[{c['seed']}] INCOMPLETE {type(error).__name__}: {error}", flush=True)
                    state['budget'] = budget.status()
                    state['updated_at'] = datetime.now(timezone.utc).isoformat()
                    save_json(registry, state)
        state['status'] = 'completed_pending_analysis' if not state['failures'] else 'incomplete'
    finally:
        state['budget'] = budget.status()
        state['ended_at'] = datetime.now(timezone.utc).isoformat()
        save_json(registry, state)
        caffeinate.terminate()
    if state['failures']:
        raise RuntimeError('Incomplete blocks retained; no behavioural resampling')


if __name__ == '__main__':
    main()
