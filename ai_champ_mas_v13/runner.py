"""Run one v0.13 block: shared pre-period, then C/M/T branched from the same state."""
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess
from ai_champ_mas.autonomy_v12_analysis import summarize, portfolio_assay
from ai_champ_mas.provider import ReplayClient, ProviderError, save_json, append_json, digest
from .society import Society, CONDITIONS, python_hash

ROOT = Path(__file__).resolve().parents[1]
TOOL_FILE = 'research/v13_injected_tool_2026-11-11.json'
MATRIX_SEEDS = range(4201, 4225)
SMOKE_SEED = 4200
POST_ROUNDS = 28
SMOKE_POST_ROUNDS = 6
CALLS_PER_SOCIETY_PERIOD = 280  # same per-period allowance as v0.12 (27440 / 98)


def injection():
    tool = json.loads((ROOT / TOOL_FILE).read_text())
    return {'post_period': 4, 'sender': 'mentor-0', 'recipients': 'one staff member per organization, seeded',
            'family': 'document_register', 'tool_file': TOOL_FILE, 'tool_content_hash': python_hash(tool['content'])}


def expected_config(seed, smoke=False):
    template = json.loads((ROOT / 'configs/autonomy_v12_A_seed4101.json').read_text())
    post = SMOKE_POST_ROUNDS if smoke else POST_ROUNDS
    return {**template, 'environment': 'autonomous_v13',
            'name': f"delivery-injection-{'smoke-' if smoke else ''}seed{seed}", 'seed': seed,
            'task_rotation': (seed - 4201) % 4, 'post_rounds': post,
            'max_calls': CALLS_PER_SOCIETY_PERIOD * (template['pre_rounds'] + len(CONDITIONS) * post),
            'variant': 'A', 'conditions': list(CONDITIONS), 'injection': injection()}


def validate_config(c):
    smoke = c.get('seed') == SMOKE_SEED
    if c.get('seed') not in [*MATRIX_SEEDS, SMOKE_SEED] or c != expected_config(c['seed'], smoke):
        raise ValueError('Configuration differs from the prespecified v0.13 design')
    return c


def provenance(c):
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True))
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit, dirty = None, None
    files = [*ROOT.glob('ai_champ_mas/*.py'), *ROOT.glob('ai_champ_mas_v13/*.py'), *ROOT.glob('prompts/*.txt'),
             ROOT / 'research/education_course_2026-10-10.json']
    hashes = {str(p.relative_to(ROOT)): digest(p.read_text()) for p in sorted(files)}
    tool = ROOT / c['injection']['tool_file']
    hashes['injected_tool:' + c['injection']['tool_file']] = digest(tool.read_text())
    return {'commit': commit, 'worktree_dirty': dirty, 'source_hashes': hashes}


def preflight(c):
    return {'environment': 'autonomous_v13', 'focal_agents': 12, 'external_agents': 2,
            'conditions': list(CONDITIONS), 'post_rounds': c['post_rounds'],
            'configured_attempt_cap': c['max_calls'], 'model': c['model'],
            'reasoning_effort': c['reasoning_effort'], 'injection': c['injection'],
            'budget_note': 'Shared persistent v0.13 ledger with a conservative token-cost bound; not a provider invoice.'}


def execute(c, out, client, progress=print):
    out = Path(out)
    if out.exists():
        raise ValueError('Output exists; refusing overwrite')
    out.mkdir(parents=True)
    manifest = {'version': '0.13.0', 'status': 'running', 'live_llm': client.is_live,
                'run_kind': 'live_delivery_injection' if client.is_live else 'replay_or_fixture_not_new_evidence',
                'config': c, 'transport': getattr(client, 'transport', None), 'preflight': preflight(c),
                'provenance': provenance(c), 'started_at': datetime.now(timezone.utc).isoformat()}
    save_json(out / 'manifest.json', manifest)
    world, worlds = Society(c), {}
    save_json(out / 'initial_state.json', world.snapshot())

    def advance(w, arm):
        folder = out / arm
        folder.mkdir(exist_ok=True)
        start = 0 if arm == 'shared' and w.round == -1 else len(w.events)
        if client.is_live and shutil.disk_usage(out).free < 3 * 1024**3:
            raise ProviderError('Disk guard reached; no new model request sent')
        w.step(client, arm)
        for event in w.events[start:]:
            append_json(folder / 'events.jsonl', event)
        save_json(folder / 'checkpoint.json', w.snapshot())
        if progress:
            progress(f'{arm}: period {w.round} complete; calls={client.calls}; artifacts={len(w.artifacts)}')
        manifest.update(calls=client.calls, usage=client.usage)
        save_json(out / 'manifest.json', manifest)
    try:
        for _ in range(c['pre_rounds']):
            advance(world, 'shared')
        prefix = world.snapshot()
        save_json(out / 'branch_point.json', prefix)
        manifest['branch_point_hash'] = digest(prefix)
        manifest['designated_recipients'] = list(world.designated)
        worlds = {arm: world.branch_condition(arm) for arm in CONDITIONS}
        for i in range(c['post_rounds']):
            k = (i + c['seed']) % len(CONDITIONS)
            for arm in CONDITIONS[k:] + CONDITIONS[:k]:
                advance(worlds[arm], arm)
        for arm, w in worlds.items():
            save_json(out / arm / 'summary.json', summarize(w))
            save_json(out / arm / 'portfolio_assay.json', portfolio_assay(w))
        manifest.update(status='completed', final_state_hashes={arm: digest(w.snapshot()) for arm, w in worlds.items()})
    except BaseException as error:
        manifest.update(status='incomplete', failure_type=type(error).__name__)
        for arm, w in (worlds or {'shared': world}).items():
            save_json(out / f'incomplete-{arm}.json', w.snapshot())
        raise
    finally:
        manifest.update(calls=client.calls, usage=client.usage, ended_at=datetime.now(timezone.utc).isoformat())
        save_json(out / 'manifest.json', manifest)
    return manifest


def run_live(c, out, key, budget, progress=print):
    from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
    return execute(c, out, PrefixThenLive(None, out, c, key, budget=budget), progress)


def replay(source, out, progress=None):
    source = Path(source)
    original = json.loads((source / 'manifest.json').read_text())
    if original['status'] != 'completed':
        raise ValueError('completed source required')
    client = ReplayClient(source / 'calls.jsonl')
    result = execute(original['config'], out, client, progress)
    if client.calls != len(client.records) or result['final_state_hashes'] != original['final_state_hashes']:
        result['status'] = 'replay_mismatch'
        save_json(Path(out) / 'manifest.json', result)
        raise ProviderError('Replay mismatch')
    result['replay_matches'] = str(source.resolve())
    save_json(Path(out) / 'manifest.json', result)
    return result
