import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from ai_champ_mas.provider import OpenAIClient
from ai_champ_mas.autonomy_v11_runner import execute, replay, ROOT
from test_autonomy_v11 import plan

sys.path.insert(0, str(ROOT/'scripts'))
from audit_v11_batch import audit_pair


class V11AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.source = Path(cls.tmp.name)/'source'
        cls.replayed = Path(cls.tmp.name)/'replay'
        c = json.loads((ROOT/'configs/autonomy_v11_seed101.json').read_text())
        client = OpenAIClient(c, cls.source/'calls.jsonl', 'offline-software-fixture')
        client.is_live = False
        def response(request, **kw):
            return io.BytesIO(json.dumps({'status': 'completed', 'id': 'fixture', 'model': 'gpt-6-luna', 'usage': {},
                'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(plan())}]}]}).encode())
        with patch.object(client.opener, 'open', side_effect=response):
            m = execute(c, cls.source, client, progress=None)
        replay(cls.source, cls.replayed, progress=None)
        cls.frozen = {'configurations': [c], 'source_hashes': m['provenance']['source_hashes'],
                      'frozen_at_utc': '1970-01-01T00:00:00+00:00'}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_full_fixture_resource_and_replay_audit(self):
        result = audit_pair(self.source, self.replayed, self.frozen, require_live=False)
        self.assertEqual(result['calls'], 700)
        self.assertTrue(result['arms']['I']['checks']['fixed_duty_cost'])

    def test_changed_state_is_rejected(self):
        path = self.source/'I'/'checkpoint.json'
        original = path.read_bytes()
        state = json.loads(original)
        state['agents']['mentor-0']['effort'] += 1
        path.write_text(json.dumps(state))
        try:
            with self.assertRaises(AssertionError):
                audit_pair(self.source, self.replayed, self.frozen, require_live=False)
        finally:
            path.write_bytes(original)


if __name__ == '__main__':
    unittest.main()
