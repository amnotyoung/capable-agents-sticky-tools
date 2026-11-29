"""Separately labelled v0.12 replay that reuses recorded host-dependent tool failures.

The frozen replay reuses stored model responses but re-executes Python tools.
A live 5-second wall-clock ``execution_timeout`` is a property of the host at
that moment, not of the code, so a fresh execution can succeed and change the
next observation (research/v12_replay_diagnosis_2026-10-18.json).

This path replays a completed pair from its initial state with the frozen
runner and, only where the live event log recorded ``execution_timeout`` for
that plan/artifact/invocation, returns the recorded failure instead of
executing again. Every other tool call is executed fresh. It passes only if
all stored responses are consumed under the unchanged strict request equality
and both final state hashes equal the original manifest.

It does not modify frozen sources, the source run or an earlier replay folder,
and it makes no model or network call. A pass is recorded as
``recorded_host_failure_replay``; it does not relabel the frozen replay result.

    python3 scripts/replay_v12_recorded_tools.py runs/autonomy-v12-A-seed4102 \
        --output runs/autonomy-v12-A-seed4102-replay-recorded-tools
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import argparse
import json
import socket
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import ProviderError, digest, save_json, append_json  # noqa: E402

HOST_DEPENDENT_ERRORS = ('execution_timeout',)
KIND = 'recorded_host_failure_replay'


def recorded_failures(events):
    """Map (plan id, artifact id, invocation index) -> recorded host-dependent failure."""
    result, plan = {}, None
    for e in events:
        if e['kind'] == 'plan':
            plan = e
        elif e['kind'] == 'code_execution' and e['result'].get('error') in HOST_DEPENDENT_ERRORS:
            if e.get('service_id') or not plan or plan['round'] != e['round']:
                raise ValueError(f"Host failure outside a plan cannot be mapped: {e['id']}")
            result[(plan['id'], e['artifact_id'], 0)] = {
                'event_id': e['id'], 'round': e['round'], 'actor': e['actor'], 'result': deepcopy(e['result'])}
        elif e['kind'] == 'artifact_tested':
            for n, test in enumerate(e['results']):
                if test.get('error') in HOST_DEPENDENT_ERRORS:
                    if not plan or plan['round'] != e['round']:
                        raise ValueError(f"Host failure outside a plan cannot be mapped: {e['id']}")
                    result[(plan['id'], e['artifact_id'], n)] = {
                        'event_id': e['id'], 'round': e['round'], 'actor': e['actor'], 'test_index': n,
                        'result': {'ok': False, 'error': test['error'], 'executed': []}}
    return result


class RecordedToolExecutor:
    """Wraps ``Society.execute``; substitutes only recorded host-dependent failures."""

    def __init__(self, failures_by_arm, original_execute, log_path=None):
        self.failures = failures_by_arm
        self.original = original_execute
        self.log_path = log_path
        self.arm = None            # set while a world step is running
        self.counts = Counter()
        self.used = []
        self.invocations = 0

    def step(self, original_step):
        executor = self

        def wrapped(world, client, arm):
            executor.arm = arm
            try:
                return original_step(world, client, arm)
            finally:
                executor.arm = None
        return wrapped

    def method(self):
        """Plain function for patching onto the class, so the world is bound as the first argument."""
        executor = self

        def execute(world, entry, payload, allowed):
            return executor.execute(world, entry, payload, allowed)
        return execute

    def execute(self, world, entry, payload, allowed):
        if self.arm is None:   # e.g. the end-of-run portfolio assay: always fresh
            return self.original(world, entry, payload, allowed)
        arm = self.arm
        plan = next((e for e in reversed(world.events) if e['kind'] == 'plan' and e['round'] == world.round), None)
        pid = plan['id'] if plan else None
        index = self.counts[(arm, pid, entry)]
        self.counts[(arm, pid, entry)] += 1
        key = (pid, entry, index)
        # The shared prefix is copied into both arms, so either arm's log identifies it.
        recorded = self.failures['N' if arm == 'shared' else arm].get(key)
        if arm == 'shared' and recorded and recorded['round'] > world.round:
            recorded = None
        began = time.monotonic()
        if recorded:
            result = deepcopy(recorded['result'])
            self.used.append({'arm': arm, 'key': list(key), **recorded})
        else:
            result = self.original(world, entry, payload, allowed)
        self.invocations += 1
        if self.log_path:
            append_json(self.log_path, {
                'arm': arm, 'round': world.round, 'plan_id': pid, 'artifact_id': entry, 'invocation_index': index,
                'payload_hash': digest(payload), 'substituted_recorded_failure': bool(recorded),
                'ok': result.get('ok'), 'error': result.get('error'),
                'seconds_in_this_replay': round(time.monotonic() - began, 4)})
        return result

    def unused(self, shared_rounds_end):
        """Recorded failures never reached. Shared-prefix entries appear in both arm logs."""
        used = {(u['arm'], tuple(u['key'])) for u in self.used}
        missing = []
        for arm, table in self.failures.items():
            for key, row in table.items():
                owner = 'shared' if row['round'] <= shared_rounds_end else arm
                if (owner, key) not in used:
                    missing.append({'arm': arm, 'key': list(key), 'event_id': row['event_id']})
        return missing


def replay(source, out):
    from ai_champ_mas.autonomy_v12 import Society
    from ai_champ_mas.autonomy_v12_runner import execute
    from ai_champ_mas.provider import OpenAIClient, ReplayClient
    source, out = Path(source), Path(out)
    original = json.loads((source / 'manifest.json').read_text())
    if original['status'] != 'completed':
        raise ValueError('completed source required')
    finals = {arm: json.loads((source / arm / 'checkpoint.json').read_text()) for arm in ('N', 'I')}
    failures = {arm: recorded_failures(finals[arm]['events']) for arm in ('N', 'I')}
    shared_end = finals['N']['post_start'] - 1
    del finals
    client = ReplayClient(source / 'calls.jsonl')
    executor = RecordedToolExecutor(failures, Society.execute, out.parent / (out.name + '-tool-invocations.jsonl'))
    if executor.log_path.exists():
        raise ValueError('Tool invocation log exists; refusing overwrite')
    with patch.object(Society, 'step', executor.step(Society.step)), \
            patch.object(Society, 'execute', executor.method()), \
            patch.object(OpenAIClient, 'complete', side_effect=AssertionError('No new model call allowed')), \
            patch.object(socket.socket, 'connect', side_effect=AssertionError('No network allowed')):
        result = execute(original['config'], out, client, progress=None)
    unused = executor.unused(shared_end)
    matches = (client.calls == len(client.records)
               and result['final_state_hashes'] == original['final_state_hashes'] and not unused)
    result.update(
        replay_kind=KIND,
        status='completed' if matches else 'replay_mismatch',
        stored_responses=len(client.records),
        recorded_host_failures={arm: len(table) for arm, table in failures.items()},
        substituted_recorded_failures=executor.used,
        unused_recorded_failures=unused,
        tool_invocations=executor.invocations,
        original_final_state_hashes=original['final_state_hashes'],
        note='Model responses and recorded execution_timeout returns are reused; all other tool calls are '
             'executed fresh. Separate from the frozen replay, whose recorded outcome is unchanged.')
    if matches:
        result[KIND + '_matches'] = str(source.resolve())
    save_json(out / 'manifest.json', result)
    if not matches:
        raise ProviderError('Recorded-tool replay mismatch')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = replay(args.source, args.output)
    print(json.dumps({'status': result['status'], 'calls': result['calls'],
                      'substituted': len(result['substituted_recorded_failures']),
                      'tool_invocations': result['tool_invocations']}))


if __name__ == '__main__':
    main()
