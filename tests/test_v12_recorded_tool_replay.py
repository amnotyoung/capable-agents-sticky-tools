from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from replay_v12_recorded_tools import recorded_failures, RecordedToolExecutor

TIMEOUT = {'ok': False, 'error': 'execution_timeout', 'executed': []}


def plan(pid, rnd, actor='a'):
    return {'kind': 'plan', 'id': pid, 'round': rnd, 'actor': actor}


class RecordedToolReplayTests(unittest.TestCase):
    def events(self):
        return [
            plan('p1', 1),
            {'kind': 'code_execution', 'id': 'e1', 'round': 1, 'actor': 'a', 'artifact_id': 'x', 'result': TIMEOUT},
            plan('p2', 3),
            {'kind': 'artifact_tested', 'id': 'e2', 'round': 3, 'actor': 'a', 'artifact_id': 'y',
             'results': [{'passed': True, 'error': None}, {'passed': False, 'error': 'execution_timeout'}]},
            plan('p3', 4),
            {'kind': 'code_execution', 'id': 'e3', 'round': 4, 'actor': 'a', 'artifact_id': 'x',
             'result': {'ok': False, 'error': 'KeyError: k', 'executed': []}},
        ]

    def test_only_host_dependent_failures_are_mapped(self):
        table = recorded_failures(self.events())
        self.assertEqual(set(table), {('p1', 'x', 0), ('p2', 'y', 1)})
        self.assertEqual(table[('p2', 'y', 1)]['result'], TIMEOUT)

    def test_background_or_unplanned_timeout_is_refused(self):
        service = [plan('p1', 1), {'kind': 'code_execution', 'id': 'e1', 'round': 1, 'actor': 'a',
                                   'artifact_id': 'x', 'service_id': 's', 'result': TIMEOUT}]
        with self.assertRaisesRegex(ValueError, 'cannot be mapped'):
            recorded_failures(service)
        stale = [plan('p1', 1), {'kind': 'code_execution', 'id': 'e1', 'round': 2, 'actor': 'a',
                                 'artifact_id': 'x', 'result': TIMEOUT}]
        with self.assertRaisesRegex(ValueError, 'cannot be mapped'):
            recorded_failures(stale)

    def executor(self):
        fresh = []

        def original(world, entry, payload, allowed):
            fresh.append((world.round, entry))
            return {'ok': True, 'value': 1, 'executed': [entry]}
        table = recorded_failures(self.events())
        return RecordedToolExecutor({'N': table, 'I': {}}, original), fresh

    def run_step(self, executor, arm, world, calls):
        def step(w, client, a):
            return [executor.execute(w, entry, {}, set()) for entry in calls]
        return executor.step(step)(world, None, arm)

    def test_substitutes_exact_invocation_and_runs_everything_else(self):
        executor, fresh = self.executor()
        world = SimpleNamespace(round=3, events=[plan('p2', 3)])
        results = self.run_step(executor, 'N', world, ['y', 'y'])
        self.assertTrue(results[0]['ok'])
        self.assertEqual(results[1], TIMEOUT)
        self.assertEqual(fresh, [(3, 'y')])
        # Same plan id in the other arm has no recorded failure and runs fresh.
        other = self.run_step(executor, 'I', world, ['y', 'y'])
        self.assertTrue(all(r['ok'] for r in other))
        self.assertEqual(len(executor.used), 1)

    def test_calls_outside_a_step_are_always_fresh(self):
        executor, fresh = self.executor()
        world = SimpleNamespace(round=1, events=[plan('p1', 1)])
        self.assertTrue(executor.execute(world, 'x', {}, set())['ok'])
        self.assertEqual(executor.used, [])

    def test_patched_class_methods_bind_the_world(self):
        from unittest.mock import patch

        class World:
            round = 3
            events = [plan('p2', 3)]

            def execute(self, entry, payload, allowed):
                raise AssertionError('patched out')

            def step(self, client, arm):
                return [self.execute('y', {}, set()), self.execute('y', {}, set())]
        executor, fresh = self.executor()
        with patch.object(World, 'step', executor.step(World.step)), \
                patch.object(World, 'execute', executor.method()):
            results = World().step(None, 'N')
        self.assertEqual([r.get('error') for r in results], [None, 'execution_timeout'])
        self.assertEqual(fresh, [(3, 'y')])

    def test_shared_prefix_and_unused_accounting(self):
        executor, _ = self.executor()
        world = SimpleNamespace(round=1, events=[plan('p1', 1)])
        self.assertEqual(self.run_step(executor, 'shared', world, ['x']), [TIMEOUT])
        missing = executor.unused(shared_rounds_end=1)
        self.assertEqual([m['event_id'] for m in missing], ['e2'])
        self.run_step(executor, 'N', SimpleNamespace(round=3, events=[plan('p2', 3)]), ['y', 'y'])
        self.assertEqual(executor.unused(shared_rounds_end=1), [])


if __name__ == '__main__':
    unittest.main()
