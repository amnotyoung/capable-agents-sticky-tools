"""Audit three isolated diagnostics and attach their results to a completed batch."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import digest, save_json
from ai_champ_mas.autonomy_v11 import Society
from audit_autonomy_run import has_answer_key


def read(path):
    return json.loads(Path(path).read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result', type=Path)
    args = parser.parse_args()
    result = read(args.result)
    assert result['status'] == 'three_v11_pairs_completed_audited_and_replayed'
    frozen = read(ROOT/'research/v11_frozen_protocol_2026-10-13.json')
    probes = {}
    for label, folder in [('initial', 'autonomy-v11-probe-initial'), ('N', 'autonomy-v11-probe-post-N'), ('I', 'autonomy-v11-probe-post-I')]:
        source = ROOT/'runs'/folder
        replayed = ROOT/'runs'/(folder+'-replay')
        m, r = read(source/'manifest.json'), read(replayed/'manifest.json')
        assert m['status'] == r['status'] == 'completed'
        assert m['live_llm'] and not r['live_llm']
        assert m['provenance']['source_hashes'] == frozen['source_hashes']
        summary = read(source/'summary.json')
        assert summary == read(replayed/'summary.json') and summary['society_state_unchanged']
        expected_hash = digest(Society(m['config']).snapshot()) if label == 'initial' else digest(read(ROOT/f'runs/autonomy-v11-seed101/{label}/checkpoint.json'))
        assert m['input_state_hash'] == expected_hash
        calls = [x for line in (source/'calls.jsonl').read_text().splitlines() if 'parsed' in (x := json.loads(line))]
        assert len(calls) == 48 and len({json.dumps(x['metadata'], sort_keys=True) for x in calls}) == 48
        assert all(not has_answer_key(json.loads(x['request']['input'][1]['content'])) for x in calls)
        assert Counter(x['metadata']['domain'] for x in calls) == {d: 12 for d in ['facts', 'review', 'development', 'maintenance']}
        attempts = {}
        for path in sorted((source/'network_attempts').glob('*.jsonl')):
            for line in path.read_text().splitlines():
                row = json.loads(line)
                if row.get('record_type') == 'result':
                    attempts[row['call']] = row
        assert sorted(attempts) == list(range(1, m['calls']+1)) and m['calls'] <= 72
        tokens = {k: sum((x.get('usage') or {}).get(k, 0) for x in attempts.values()) for k in ['input_tokens', 'output_tokens']}
        cached = sum((x.get('usage') or {}).get('input_tokens_details', {}).get('cached_tokens', 0) for x in attempts.values())
        writes = sum((x.get('usage') or {}).get('input_tokens_details', {}).get('cache_write_tokens', 0) for x in attempts.values())
        assert tokens == m['usage']
        price = frozen['preflight']['pricing_reference']
        cost = ((tokens['input_tokens']-cached-writes)*price['usd_per_million_input'] + cached*price['usd_per_million_cached_input'] + writes*price['usd_per_million_cache_write'] + tokens['output_tokens']*price['usd_per_million_output'])/1e6
        probes[label] = {'directory': str(source), 'replay_directory': str(replayed), 'calls': m['calls'],
                         'summary': summary, 'exact_replay': True, 'input_state_unchanged': True,
                         'estimated_usd_returned_usage': cost, 'usage': {**tokens, 'cached_input_tokens': cached, 'cache_write_tokens': writes},
                         'attempt_statuses': dict(Counter(x['status'] for x in attempts.values()))}
    result['probes'] = probes
    result['total_api_attempts_with_probes'] = sum(b['calls'] for b in result['blocks'])+sum(p['calls'] for p in probes.values())
    result['total_estimated_usd_with_probes'] = sum(b['estimated_usd_returned_usage'] for b in result['blocks'])+sum(p['estimated_usd_returned_usage'] for p in probes.values())
    assert result['total_api_attempts_with_probes'] <= 12216
    baseline = probes['initial']['summary']['by_domain']
    result['capability_limit'] = {'initial_passes': baseline, 'interpretation': 'Standardized-evidence probes do not calibrate human novice skill. No parameters were tuned from these scores.'}
    save_json(args.result, result)
    print(json.dumps({'total_attempts': result['total_api_attempts_with_probes'], 'estimated_usd': result['total_estimated_usd_with_probes']}))


if __name__ == '__main__':
    main()
