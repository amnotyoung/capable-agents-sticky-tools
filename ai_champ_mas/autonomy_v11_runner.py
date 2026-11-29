from datetime import datetime, timezone
from pathlib import Path
import json
from .autonomy_v11 import Society
from .autonomy_v11_analysis import summarize, portfolio_assay, compare
from .provider import ReplayClient, ProviderError, save_json, append_json, digest

ROOT = Path(__file__).resolve().parents[1]


def validate_config(c):
    template = json.loads((ROOT/'configs/autonomy_v11_seed101.json').read_text())
    if set(c) != set(template) or c.get('environment') != 'autonomous_v11':
        raise ValueError('v0.11 configuration required')
    fixed = {'organizations': 3, 'staff_per_organization': 3, 'external_mentors': 2,
             'pre_rounds': 2, 'post_rounds': 24, 'active_rounds': 8, 'effort_per_round': 4,
             'max_microactions': 1, 'jobs_per_org_period': 2}
    if any(c[k] != v for k, v in fixed.items()):
        raise ValueError('this v0.11 implementation is the 12+2 mechanical pilot')
    if c['training_session_rounds'] not in [[0, 2, 4, 6], [0, 1, 2, 3]] or c['hackathon_round'] != 7:
        raise ValueError('v0.11 pilot schedule mismatch')
    if c['model'] != 'gpt-6-luna' or c['reasoning_effort'] != 'medium':
        raise ValueError('keep the user-selected model/effort')
    if c['exposure_training_overlap'] not in [1, 2, 3, 4, 5] or c['coding_history_people'] not in [0, 1, 2]:
        raise ValueError('invalid initial marginal construction')
    for k in ['max_calls', 'max_output_tokens', 'max_input_chars', 'timeout_seconds', 'max_observation_chars',
              'transport_concurrency', 'claim_duration_periods', 'reference_change_periods',
              'service_lease_periods', 'execution_slots_per_org', 'training_slots_per_round',
              'guest_slots_per_cohort', 'hackathon_capacity']:
        if type(c[k]) is not int or c[k] < 1:
            raise ValueError('invalid config: '+k)
    if c['max_calls'] < 3500 or c['transport_concurrency'] > 4:
        raise ValueError('invalid call/worker cap')
    if c['max_observation_chars']+25000 > c['max_input_chars']:
        raise ValueError('leave room for schema and system instructions')
    if type(c['seed']) is not int or c['task_rotation'] not in range(4):
        raise ValueError('invalid seed/rotation')
    allowed = {'training', 'training_network', 'alumni_lectures', 'hackathon', 'repository', 'lab', 'certification'}
    if set(c['components'])-allowed or len(c['components']) != len(set(c['components'])):
        raise ValueError('unknown/repeated component')
    if type(c['recurrence_span']) is not int or not 1 <= c['recurrence_span'] <= 8:
        raise ValueError('recurrence_span must be1..8')
    if c['initial_reference_distribution'] not in ['concentrated', 'redundant']:
        raise ValueError('unknown initial reference distribution')
    if c['memory_access'] not in ['recent', 'searchable']:
        raise ValueError('unknown memory access')
    if type(c['memory_max_results']) is not int or not 1 <= c['memory_max_results'] <= 8:
        raise ValueError('memory result count invalid')
    if type(c['memory_result_chars']) is not int or not 1000 <= c['memory_result_chars'] <= 16000:
        raise ValueError('memory result size invalid')
    if set(c['action_costs']) != set(template['action_costs']) or any(type(x) is not int or not 1 <= x <= 3 for x in c['action_costs'].values()):
        raise ValueError('unknown or invalid action cost')
    if c['max_decisions_per_period'] != 4 or c['planning_window_periods'] != 8:
        raise ValueError('v0.11 pilot uses4decisions and8period planning window')
    return c


def preflight(c):
    return {'environment': 'autonomous_v11', 'focal_agents': 12, 'external_agents': 2, 'total_agents': 14,
        'initial_decisions': 700, 'maximum_successful_calls': 3500, 'configured_attempt_cap': c['max_calls'],
        'allowance': 'at most4one-action decisions plus1independent AI-tool call per actor-period; effort remains4',
        'model': c['model'], 'reasoning_effort': c['reasoning_effort'],
        'implemented_factors': {k: c[k] for k in ['recurrence_span', 'initial_reference_distribution', 'memory_access', 'action_costs', 'training_session_rounds']},
        'focal_duty_units': 30, 'external_duty_units': 8,
        'claim': 'Empirically informed synthetic entry states; personal skills not human-calibrated.',
        'pricing_reference': {'url': 'https://developers.openai.com/api/docs/pricing', 'checked_on': '2026-10-13',
            'tier': 'standard short context', 'usd_per_million_input': 0.10, 'usd_per_million_cached_input': 0.01,
            'usd_per_million_cache_write': 0.125, 'usd_per_million_output': 0.50},
        'cost_note': 'Usage-based estimate after the run; not a bill. Original selected model, no fallback or automatic scaling.'}


def execute(c, out, client, progress=print):
    from .runner import provenance
    out = Path(out)
    if out.exists():
        raise ValueError('Output exists; refusing overwrite')
    out.mkdir(parents=True)
    manifest = {'version': '0.11.0', 'status': 'running', 'live_llm': client.is_live,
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
        w.step(client, arm)
        for event in w.events[start:]:
            append_json(folder/'events.jsonl', event)
        save_json(folder/'checkpoint.json', w.snapshot())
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


def run_live(c, out, key, progress=print):
    from .autonomy_v11_transport import PrefixThenLive
    return execute(c, out, PrefixThenLive(None, out, c, key), progress)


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
