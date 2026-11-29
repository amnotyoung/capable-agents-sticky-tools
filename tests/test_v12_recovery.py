import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from recover_v12_pairs import recovery_counts,verify_prefix,attempts
from ai_champ_mas.autonomy_v12_budget import Budget
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.autonomy_v12_runner import execute
from ai_champ_mas.provider import ProviderError,canonical
from ai_champ_mas.schema import obj,string
from test_autonomy_v11 import plan
from test_autonomy_v10 import step
from test_v11_transport import response

class RecoveryTests(unittest.TestCase):
    def row(self,n,status,**kw):
        return {'call':n,'status':status,'metadata':{'actor':'a'},**kw}
    def test_520_is_charged_to_existing_retry_limit(self):
        rows={1:self.row(1,'http_error',http_status=520)}
        unresolved,counts=recovery_counts(rows)
        self.assertEqual(unresolved[0]['prior_network_failures'],1)
        self.assertEqual(counts[canonical({'actor':'a'})],1)
        rows[2]=self.row(2,'transport_error');rows[3]=self.row(3,'http_error',http_status=520)
        with self.assertRaisesRegex(ValueError,'retry limit'):recovery_counts(rows)
    def test_refusal_invalid_and_other_HTTP_are_not_recovered(self):
        for status,extra in [('completed',{}),('invalid_response',{}),('http_error',{'http_status':401}),('http_error',{'http_status':429}),('incomplete',{})]:
            with self.assertRaises(ValueError):recovery_counts({1:self.row(1,status,**extra)})
    def test_counting_saved_520_leaves_only_two_more_network_attempts(self):
        c=json.loads((ROOT/'configs/autonomy_v12_B_seed4101.json').read_text())
        request=('fixture',{},obj({'content':string()}),{'actor':'a'})
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);client=PrefixThenLive(None,out,c,'offline-fixture',budget=Budget(out/'b.sqlite'))
            client.calls=1
            client.prior_request_stats[canonical(request[3])].update(attempts=1,transport=1)
            with patch('urllib.request.OpenerDirector.open',side_effect=urllib.error.URLError('fixture')),patch('ai_champ_mas.autonomy_v12_transport.time.sleep'):
                with self.assertRaises(ProviderError):client.complete(*request)
            self.assertEqual(client.calls,3)
    def test_offline_prefix_matches_incomplete_states_without_network(self):
        c=json.loads((ROOT/'configs/autonomy_v12_B_seed4101.json').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';budget=Budget(root/'b.sqlite')
            client=PrefixThenLive(None,source,c,'offline-fixture',budget=budget);client.is_live=False;client.transport['concurrency']=1
            counter=0
            def network(*args,**kw):
                nonlocal counter
                counter+=1
                if counter==2:raise urllib.error.HTTPError('https://api.openai.com/v1/responses',520,'fixture',{},io.BytesIO(b'{}'))
                return response(json.dumps(plan([step('wait')])))
            with patch('urllib.request.OpenerDirector.open',side_effect=network):
                with self.assertRaises(ProviderError):execute(c,source,client,progress=None)
            self.assertEqual(counter,14)
            with patch('urllib.request.OpenerDirector.open',side_effect=AssertionError('No network permitted')):
                report=verify_prefix(source,root/'verified',budget)
            self.assertEqual(report['new_api_calls'],0)
            self.assertEqual(report['reused_successful_responses'],13)
            self.assertTrue(report['source_files_unchanged'])
            self.assertEqual(len(attempts(source)),14)
if __name__=='__main__':unittest.main()
