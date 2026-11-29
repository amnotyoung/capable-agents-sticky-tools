from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
from .autonomy_v12 import Society
from .autonomy_v12_analysis import summarize, portfolio_assay, compare
from .provider import ReplayClient, ProviderError, save_json, append_json, digest

ROOT = Path(__file__).resolve().parents[1]


def validate_config(c):
    from .autonomy_v12_schema import VARIANTS
    template = json.loads((ROOT/'configs/autonomy_v11_seed101.json').read_text())
    expected = {**template, 'environment':'autonomous_v12', 'name':f"minimal-model-{c.get('variant')}-seed{c.get('seed')}",
                'variant':c.get('variant'), 'seed':c.get('seed'), 'task_rotation':(c.get('seed',0)-4101)%4,
                'post_rounds':48, 'max_calls':27440}
    if c != expected or c['variant'] not in VARIANTS or c['seed'] not in range(4101,4109):
        raise ValueError('Configuration differs from prespecified 40-cell matrix')
    return c


def preflight(c):
    return {'environment':'autonomous_v12', 'focal_agents':12, 'external_agents':2,
            'initial_decisions':1372, 'maximum_successful_calls':6860, 'configured_attempt_cap':27440,
            'model':c['model'], 'reasoning_effort':c['reasoning_effort'],
            'checkpoints':[24,48], 'support_periods':8,
            'pricing_reference':{'url':'https://developers.openai.com/api/docs/pricing','checked_on':'2026-10-14',
                'usd_per_million_input':0.10,'usd_per_million_cached_input':0.01,
                'usd_per_million_cache_write':0.125,'usd_per_million_output':0.50},
            'budget_note':'All 40 pairs share a persistent USD400 conservative token-cost bound. Unknown usage retains a worst-case reservation. This is not a provider invoice.'}


def execute(c, out, client, progress=print):
    from .runner import provenance
    out = Path(out)
    if out.exists():
        raise ValueError('Output exists; refusing overwrite')
    out.mkdir(parents=True)
    manifest = {'version': '0.12.0', 'status': 'running', 'live_llm': client.is_live,
        'run_kind': 'live_grounded_entry_society' if client.is_live else 'replay_or_fixture_not_new_evidence',
        'config': c, 'transport': getattr(client, 'transport', None), 'preflight': preflight(c),
        'provenance': provenance(), 'started_at': datetime.now(timezone.utc).isoformat()}
    save_json(out/'manifest.json', manifest)
    world, worlds = Society(c), {}
    save_json(out/'initial_state.json', world.snapshot())
    def advance(w, arm):
        folder = out/arm
        folder.mkdir(exist_ok=True)
        start = 0 if arm == 'shared' and w.round == -1 else len(w.events)
        if client.is_live and shutil.disk_usage(out).free < 3*1024**3:
            raise ProviderError('Disk guard reached; no new model request sent')
        w.step(client, arm)
        for event in w.events[start:]:
            append_json(folder/'events.jsonl', event)
        save_json(folder/'checkpoint.json', w.snapshot())
        if arm != 'shared' and w.round-w.post_start+1 in [24,48]:
            h = w.round-w.post_start+1
            save_json(folder/f'checkpoint-{h}.json', w.snapshot())
            save_json(folder/f'summary-{h}.json', summarize(w))
        if progress:
            progress(f'{arm}: period {w.round} complete; calls={client.calls}; artifacts={len(w.artifacts)}; open={sum(j["status"]=="open" for j in w.jobs.values())}')
        manifest.update(calls=client.calls, usage=client.usage)
        save_json(out/'manifest.json', manifest)
    try:
        for _ in range(c['pre_rounds']):
            advance(world, 'shared')
        prefix = world.snapshot()
        save_json(out/'branch_point.json', prefix)
        manifest['branch_point_hash'] = digest(prefix)
        worlds = {arm: world.branch(arm == 'I') for arm in ['N', 'I']}
        manifest['arm_prefix_hashes'] = {arm: digest({**w.snapshot(), 'post_start': prefix['post_start'], 'components': prefix['components']}) for arm, w in worlds.items()}
        for i in range(c['post_rounds']):
            for arm in (['N', 'I'] if (i+c['seed']) % 2 == 0 else ['I', 'N']):
                advance(worlds[arm], arm)
        summaries = {arm: summarize(w) for arm, w in worlds.items()}
        for arm, w in worlds.items():
            save_json(out/arm/'summary.json', summaries[arm])
            save_json(out/arm/'portfolio_assay.json', portfolio_assay(w))
        save_json(out/'comparison.json', compare(summaries))
        manifest.update(status='completed', final_state_hashes={arm: digest(w.snapshot()) for arm, w in worlds.items()})
    except BaseException as error:
        manifest.update(status='incomplete', failure_type=type(error).__name__)
        for arm, w in (worlds or {'shared': world}).items():
            save_json(out/f'incomplete-{arm}.json', w.snapshot())
        raise
    finally:
        manifest.update(calls=client.calls, usage=client.usage, ended_at=datetime.now(timezone.utc).isoformat())
        save_json(out/'manifest.json', manifest)
    return manifest


def run_live(c, out, key, budget, progress=print):
    from .autonomy_v12_transport import PrefixThenLive
    return execute(c, out, PrefixThenLive(None, out, c, key, budget=budget), progress)


def replay(source, out, progress=print):
    source = Path(source)
    original = json.loads((source/'manifest.json').read_text())
    if original['status'] != 'completed':
        raise ValueError('completed source required')
    client = ReplayClient(source/'calls.jsonl')
    result = execute(original['config'], out, client, progress)
    if client.calls != len(client.records) or result['final_state_hashes'] != original['final_state_hashes']:
        result['status'] = 'replay_mismatch'
        save_json(Path(out)/'manifest.json', result)
        raise ProviderError('Replay mismatch')
    result['replay_matches'] = str(source.resolve())
    save_json(Path(out)/'manifest.json', result)
    return result
