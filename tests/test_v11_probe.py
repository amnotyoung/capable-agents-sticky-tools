import json
from pathlib import Path
import tempfile
import unittest
from ai_champ_mas.autonomy_v11 import Society
from ai_champ_mas.autonomy_v11_probe import build_tasks, execute_probe
from ai_champ_mas.provider import digest
from ai_champ_mas.runner import ROOT
from test_autonomy_v07 import DOC


class V11ProbeTests(unittest.TestCase):
    def test_isolated_pre_and_post_fixture_probes(self):
        c = json.loads((ROOT/'configs/autonomy_v11_seed101.json').read_text())
        world = Society(c)
        before = digest(world.snapshot())
        for label in ['initial-diagnostic', 'post-N']:
            tasks = build_tasks(world, label)
            self.assertEqual(len(tasks), 48)
            self.assertTrue(all('expected' not in t['observation'] for t in tasks))
            self.assertEqual(before, digest(world.snapshot()))
            class Fixture:
                is_live = False
                calls = 0
                usage = {'input_tokens': 0, 'output_tokens': 0}
                def complete(self, system, observation, schema, metadata):
                    task = tasks[self.calls]
                    self.calls += 1
                    return {'content': DOC if task['domain'] in ['development', 'maintenance'] else json.dumps({'answers': task['job']['expected']})}
            with tempfile.TemporaryDirectory() as tmp:
                checkpoint = None
                if label != 'initial-diagnostic':
                    checkpoint = Path(tmp)/'state.json'
                    checkpoint.write_text(json.dumps(world.snapshot()))
                out = Path(tmp)/'probe'
                result = execute_probe(c, out, Fixture(), checkpoint, label)
                self.assertEqual(result['calls'], 48)
                summary = json.loads((out/'summary.json').read_text())
                self.assertTrue(summary['society_state_unchanged'])
                self.assertTrue(all(r['passed_all'] for r in summary['rows']))


if __name__ == '__main__':
    unittest.main()
