import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from ai_champ_mas.provider import ProviderError,append_json,canonical
from ai_champ_mas.resume import PrefixThenLive
from ai_champ_mas.schema import obj,string

SCHEMA=obj({'content':string(40)})


def request(i):return ('system',{'value':i},SCHEMA,{'actor':str(i),'kind':'decision','round':0,'arm':'N'})


def record(i,call,parsed=True):
    system,obs,schema,meta=request(i)
    r={'call':call,'record_type':'result','metadata':meta,'request':{
        'input':[{'role':'system','content':system},{'role':'user','content':canonical(obs)}],
        'text':{'format':{'schema':schema}}},'status':'completed' if parsed else 'transport_error','usage':{'input_tokens':1,'output_tokens':1}}
    if parsed:r['parsed']={'content':'cached-'+str(i)}
    return r


class ResumeTests(unittest.TestCase):
    def test_fresh_concurrent_client_starts_with_no_cache_or_prior_attempts(self):
        with tempfile.TemporaryDirectory() as d:
            client=PrefixThenLive(None,Path(d),{'max_calls':4},'test')
            self.assertEqual(client.calls,0)
            self.assertEqual(client.prefix,[])
            class Fake:
                def __init__(self,c,path,key):self.path=path;self.calls=0;self.usage={'input_tokens':0,'output_tokens':0}
                def complete(self,system,obs,schema,meta):
                    self.calls+=1;r=record(obs['value'],self.calls);append_json(self.path,r)
                    self.usage={'input_tokens':1,'output_tokens':1};return r['parsed']
            with patch('ai_champ_mas.resume.OpenAIClient',Fake):
                values=client.complete_many([request(i) for i in range(4)])
            self.assertEqual(client.calls,4)
            self.assertEqual(len(values),4)
            self.assertEqual(client.usage,{'input_tokens':4,'output_tokens':4})

    def test_missing_key_stops_before_a_fresh_run(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ProviderError,'not configured'):
                PrefixThenLive(None,Path(d)/'not-created',{'max_calls':4},'')
            self.assertFalse((Path(d)/'not-created').exists())

    def setup_client(self,folder,cap=10):
        source=folder/'source';source.mkdir();output=folder/'output';output.mkdir()
        (source/'manifest.json').write_text(json.dumps({'calls':2}))
        append_json(source/'calls.jsonl',record(0,1));append_json(source/'calls.jsonl',record(1,2,False))
        return PrefixThenLive(source,output,{'max_calls':cap},'test'),output

    def test_parallel_results_remain_in_logical_order_and_retry_counts(self):
        with tempfile.TemporaryDirectory() as d:
            client,out=self.setup_client(Path(d),5)
            class Fake:
                def __init__(self,c,path,key):self.path=path;self.calls=0;self.usage={'input_tokens':0,'output_tokens':0}
                def complete(self,system,obs,schema,meta):
                    self.calls+=1;i=obs['value'];r=record(i,self.calls)
                    if i==1 and self.calls==3:
                        r.pop('parsed');r['status']='transport_error';append_json(self.path,r)
                        raise ProviderError('API transport failure; pair is incomplete')
                    time.sleep(.02 if i==1 else .005)
                    r['parsed']={'content':'new-'+str(i)};append_json(self.path,r)
                    self.usage={'input_tokens':1,'output_tokens':1};return r['parsed']
            with patch('ai_champ_mas.resume.OpenAIClient',Fake):values=client.complete_many([request(i) for i in range(3)])
            self.assertEqual([v['content'] for v in values],['cached-0','new-1','new-2'])
            self.assertEqual(client.calls,5)
            rows=[json.loads(l) for l in (out/'calls.jsonl').read_text().splitlines()]
            self.assertEqual([r['metadata']['actor'] for r in rows if 'parsed' in r],['0','1','2'])

    def test_recorded_input_cannot_change(self):
        with tempfile.TemporaryDirectory() as d:
            client,out=self.setup_client(Path(d));r=list(request(0));r[1]={'value':999}
            with patch('ai_champ_mas.resume.OpenAIClient') as network:
                with self.assertRaisesRegex(ProviderError,'Recorded request changed'):client.complete_many([tuple(r)])
                network.assert_not_called()

    def test_cap_includes_prior_failed_attempts(self):
        with tempfile.TemporaryDirectory() as d:
            client,out=self.setup_client(Path(d),2)
            with patch('ai_champ_mas.resume.OpenAIClient') as network:
                with self.assertRaisesRegex(ProviderError,'Call cap'):client.complete_many([request(0),request(1)])
                network.assert_not_called()
            self.assertEqual(client.calls,2)


if __name__=='__main__':unittest.main()
