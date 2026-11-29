import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from run_v12_holdout import TARGETS, unresolved_429, verify_prefix
from recover_v12_pairs import attempts
from ai_champ_mas.autonomy_v12_budget import Budget
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.autonomy_v12_runner import execute
from ai_champ_mas.provider import ProviderError
from test_autonomy_v11 import plan
from test_autonomy_v10 import step
from test_v11_transport import response

CREDIT = b'{"error":{"code":"credit_balance_exhausted","type":"insufficient_quota"}}'


class HoldoutTests(unittest.TestCase):
    def row(self, n, status, **kw):
        return {'call': n, 'status': status, 'metadata': {'actor': 'a'}, **kw}

    def test_targets_are_the_frozen_holdout(self):
        self.assertEqual(len(TARGETS), 19)
        self.assertNotIn('A-seed4105', TARGETS)
        self.assertIn('E-seed4108', TARGETS)

    def test_only_credit_429_is_resumable(self):
        report = unresolved_429({1: self.row(1, 'http_error', http_status=429, error_code='credit_balance_exhausted')})
        self.assertEqual(report[0]['prior_attempts'], 1)
        for status, extra in [('http_error', {'http_status': 520}), ('http_error', {'http_status': 401}),
                              ('invalid_response', {}), ('incomplete', {})]:
            with self.assertRaises(ValueError):
                unresolved_429({1: self.row(1, status, **extra)})
        rows = {i: self.row(i, 'http_error', http_status=429) for i in range(1, 5)}
        with self.assertRaisesRegex(ValueError, 'retry limit'):
            unresolved_429(rows)

    def test_offline_prefix_after_credit_stop_uses_no_network(self):
        c = json.loads((ROOT / 'configs/autonomy_v12_B_seed4105.json').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root / 'source'; budget = Budget(root / 'b.sqlite')
            client = PrefixThenLive(None, source, c, 'offline-fixture', budget=budget)
            client.is_live = False; client.transport['concurrency'] = 1
            counter = 0

            def network(*args, **kw):
                nonlocal counter
                counter += 1
                if counter >= 3:
                    raise urllib.error.HTTPError('https://api.openai.com/v1/responses', 429, 'fixture', {},
                                                 io.BytesIO(CREDIT))
                return response(json.dumps(plan([step('wait')])))
            with patch('urllib.request.OpenerDirector.open', side_effect=network):
                with self.assertRaisesRegex(ProviderError, 'credit_balance_exhausted'):
                    execute(c, source, client, progress=None)
            self.assertEqual(counter, 14)
            with patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('No network permitted')):
                report = verify_prefix(source, root / 'verified', budget)
            self.assertEqual(report['new_api_calls'], 0)
            self.assertEqual(report['reused_successful_responses'], 2)
            self.assertEqual(len(report['unresolved']), 12)
            self.assertEqual(report['unresolved'][0]['error_code'], 'credit_balance_exhausted')
            self.assertTrue(report['source_files_unchanged'])
            self.assertEqual(len(attempts(source)), 14)


if __name__ == '__main__':
    unittest.main()
