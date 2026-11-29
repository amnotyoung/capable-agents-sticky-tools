"""Run the authorized frozen 12+2 pilot; no outcome-dependent retuning or resampling."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import digest, load_key, save_json, ReplayClient
from ai_champ_mas.autonomy_v11_runner import run_live, replay, validate_config
from ai_champ_mas.autonomy_v11_probe import execute_probe
from ai_champ_mas.autonomy_v11_transport import PrefixThenLive


def main():
    freeze = json.loads((ROOT/'research/v11_frozen_protocol_2026-10-13.json').read_text())
    assert all(digest((ROOT/p).read_text()) == h for p, h in freeze['source_hashes'].items())
    assert digest(json.loads((ROOT/freeze['design']).read_text())) == freeze['design_hash']
    configs = [validate_config(c) for c in freeze['configurations']]
    assert [c['seed'] for c in configs] == [101, 202, 303]
    key = load_key(ROOT/'.env')
    if not key:
        raise RuntimeError('OPENAI_API_KEY unavailable; no request sent')
    for name in ['seed101', 'seed202', 'seed303', 'probe-initial', 'probe-post-N', 'probe-post-I']:
        if (ROOT/f'runs/autonomy-v11-{name}').exists():
            raise RuntimeError('A target exists; inspect and use exact-prefix resume, never overwrite')
    state = {'version': '0.11.0', 'status': 'initial_diagnostic',
             'started_at': datetime.now(timezone.utc).isoformat(), 'completed': []}
    progress = ROOT/'runs/v11_progress_context.json'
    progress.parent.mkdir(exist_ok=True)
    save_json(progress, state)

    def probe(label, checkpoint=None):
        suffix = 'initial' if label == 'initial-diagnostic' else label
        out = ROOT/f'runs/autonomy-v11-probe-{suffix}'
        c = configs[0]
        client = PrefixThenLive(None, out, {**c, 'max_calls': 72, 'transport_concurrency': 4}, key)
        execute_probe(c, out, client, checkpoint, label)
        restored = Path(str(out)+'-replay')
        replay_client = ReplayClient(out/'calls.jsonl')
        result = execute_probe(c, restored, replay_client, checkpoint, label)
        assert replay_client.calls == len(replay_client.records)
        assert json.loads((out/'summary.json').read_text()) == json.loads((restored/'summary.json').read_text())
        result['replay_matches'] = str(out)
        save_json(restored/'manifest.json', result)
        print(f'{suffix}: diagnostic and exact replay completed; attempts={client.calls}', flush=True)

    def pair(c):
        out = ROOT/f'runs/autonomy-v11-seed{c["seed"]}'
        result = run_live(c, out, key, lambda line: print(f'[{c["seed"]}] {line}', flush=True))
        replay(out, Path(str(out)+'-replay'), progress=None)
        return {'seed': c['seed'], 'attempts': result['calls'], 'status': 'completed_and_replayed'}

    try:
        probe('initial-diagnostic')
        state['status'] = 'society_pairs_running'; save_json(progress, state)
        failures = []
        with ThreadPoolExecutor(max_workers=3) as pool:
            pending = {pool.submit(pair, c): c['seed'] for c in configs}
            for future in as_completed(pending):
                try:
                    state['completed'].append(future.result())
                except Exception as error:
                    failures.append({'seed': pending[future], 'failure_type': type(error).__name__})
                    print(f'[{pending[future]}] incomplete: {type(error).__name__}; traces retained', flush=True)
                save_json(progress, state)
        if failures:
            state['failures'] = failures
            raise RuntimeError('One or more pairs incomplete; inspect stored traces before exact-prefix resume')
        state['status'] = 'post_diagnostics'; save_json(progress, state)
        for arm in ['N', 'I']:
            probe('post-'+arm, ROOT/f'runs/autonomy-v11-seed101/{arm}/checkpoint.json')
        state['status'] = 'completed_pending_batch_audit'
    except BaseException as error:
        state.update(status='interrupted_or_incomplete', failure_type=type(error).__name__)
        raise
    finally:
        state['updated_at'] = datetime.now(timezone.utc).isoformat()
        save_json(progress, state)


if __name__ == '__main__':
    main()
