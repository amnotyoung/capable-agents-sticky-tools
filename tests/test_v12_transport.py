import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.provider import ProviderError
from ai_champ_mas.autonomy_v12_budget import Budget
from ai_champ_mas.schema import obj,string

ROOT=Path(__file__).resolve().parents[1]


def response(text,refusal=False):
    part={'type':'refusal','refusal':'fixture refusal'} if refusal else {'type':'output_text','text':text}
    return io.BytesIO(json.dumps({'status':'completed','id':'fixture','model':'gpt-6-luna',
        'usage':{'input_tokens':7,'output_tokens':3},'output':[{'type':'message','content':[part]}]}).encode())


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.c=json.loads((ROOT/'configs/autonomy_v11_seed101.json').read_text())
        self.request=('fixture',{'input':'same'},obj({'content':string()}),{'arm':'fixture','round':0,'actor':'a','kind':'decision','phase':0})

    def test_one_syntax_retry_is_identical_and_keeps_failed_usage_on_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';source.mkdir()
            client=PrefixThenLive(None,source,self.c,'offline-fixture',budget=Budget(Path(tmp)/'budget.sqlite'))
            with patch('urllib.request.OpenerDirector.open',side_effect=[response('{} extra'),response('{"content":"valid"}')]),patch('ai_champ_mas.autonomy_v12_transport.time.sleep'):
                self.assertEqual(client.complete(*self.request),{'content':'valid'})
            self.assertEqual(client.calls,2);self.assertEqual(client.usage,{'input_tokens':14,'output_tokens':6})
            records=[json.loads(l) for l in (source/'calls.jsonl').read_text().splitlines() if json.loads(l).get('record_type')=='result']
            self.assertEqual([r['status'] for r in records],['invalid_response','completed'])
            self.assertEqual(records[0]['request_hash'],records[1]['request_hash'])
            (source/'manifest.json').write_text(json.dumps({'calls':2}))
            out=Path(tmp)/'resume';out.mkdir();restored=PrefixThenLive(source,out,self.c,'offline-fixture',budget=Budget(Path(tmp)/'budget.sqlite'))
            with patch('urllib.request.OpenerDirector.open',side_effect=AssertionError('No new request allowed')):
                self.assertEqual(restored.complete(*self.request),{'content':'valid'})
            self.assertEqual(restored.usage,client.usage)

    def test_two_invalid_responses_stop_and_resume_cannot_reset_retry_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';source.mkdir();client=PrefixThenLive(None,source,self.c,'offline-fixture',budget=Budget(Path(tmp)/'budget.sqlite'))
            with patch('urllib.request.OpenerDirector.open',side_effect=[response('{} x'),response('{} x')]),patch('ai_champ_mas.autonomy_v12_transport.time.sleep'):
                with self.assertRaises(ProviderError):client.complete(*self.request)
            self.assertEqual(client.calls,2)
            (source/'manifest.json').write_text(json.dumps({'calls':2}))
            out=Path(tmp)/'resume';out.mkdir();restored=PrefixThenLive(source,out,self.c,'offline-fixture',budget=Budget(Path(tmp)/'budget.sqlite'))
            with patch('urllib.request.OpenerDirector.open',side_effect=AssertionError('No new request allowed')):
                with self.assertRaisesRegex(ProviderError,'retry budget exhausted'):restored.complete(*self.request)

    def test_refusal_is_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            client=PrefixThenLive(None,Path(tmp),self.c,'offline-fixture',budget=Budget(Path(tmp)/'budget.sqlite'))
            with patch('urllib.request.OpenerDirector.open',return_value=response('',True)) as network:
                with self.assertRaises(ProviderError):client.complete(*self.request)
            self.assertEqual(network.call_count,1)


if __name__=='__main__':unittest.main()
