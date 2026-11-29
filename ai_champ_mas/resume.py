"""Exact cached responses plus bounded concurrent transport for frozen observations."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import threading
import time

from .provider import OpenAIClient,ProviderError,append_json,canonical,save_json
from .schema import validate


class PrefixThenLive:
    is_live=True

    def __init__(self,source,output,config,key,network_enabled=True):
        if network_enabled and not key:
            raise ProviderError('OPENAI_API_KEY is not configured; no request sent')
        self.source=Path(source) if source is not None else None;self.output=Path(output);self.config=deepcopy(config);self.key=key
        self.network_enabled=network_enabled;self.position=0;self.lock=threading.Lock()
        original=json.loads((self.source/'manifest.json').read_text()) if self.source else {'calls':0}
        rows=[json.loads(line) for line in (self.source/'calls.jsonl').read_text().splitlines()] if self.source else []
        # Worker journals retain successful responses even if interruption preceded batch assembly.
        for journal in (sorted((self.source/'network_attempts').glob('attempt-*.jsonl')) if self.source else []):
            rows.extend(json.loads(line) for line in journal.read_text().splitlines())
        self.cache={};self.requests={}
        for r in rows:
            identity=canonical(r['metadata']);self.requests[identity]=r['request']
            if r.get('record_type')=='result' and 'parsed' in r:self.cache[identity]=r
        self.prefix=list(self.cache.values())
        self.prior_attempts=max([original.get('calls',0)]+[r.get('call',0) for r in rows])
        self.calls=self.prior_attempts
        self.usage={k:sum((r.get('usage') or {}).get(k,0) for r in self.prefix) for k in ['input_tokens','output_tokens']}
        self.transport={'concurrency':config.get('transport_concurrency',4),'timeout_seconds':180,'max_transport_retries':2,
            'world_semantics':'Inputs are frozen for the period and plans are applied in the original seeded order.'}

    def cached(self,request):
        system,observation,schema,metadata=request
        identity=canonical(metadata)
        expected=[{'role':'system','content':system},{'role':'user','content':canonical(observation)}]
        if identity in self.requests:
            prior=self.requests[identity]
            if prior['input']!=expected or prior['text']['format']['schema']!=schema:
                raise ProviderError('Recorded request changed; no new request sent')
        record=self.cache.get(identity)
        if record:
            validate(record['parsed'],schema);self.position+=1
            return {**record,'reused_from':str(self.source)}
        return None

    def worker(self,request):
        records=[];result=None;failure=None
        for attempt in range(3):
            with self.lock:
                if self.calls>=self.config['max_calls']:
                    return records,None,ProviderError('Call cap reached; pair is incomplete')
                self.calls+=1;number=self.calls
            folder=self.output/'network_attempts';folder.mkdir(exist_ok=True)
            path=folder/f'attempt-{number:06}.jsonl'
            config={**self.config,'timeout_seconds':self.transport['timeout_seconds']}
            client=OpenAIClient(config,path,self.key);client.calls=number-1
            try:
                result=client.complete(*request);failure=None
            except ProviderError as error:
                failure=error
            finally:
                if path.exists():
                    entries=[json.loads(line) for line in path.read_text().splitlines()]
                    records.extend({**r,'transport_timeout_seconds':config['timeout_seconds']} for r in entries)
                with self.lock:
                    for field in self.usage:self.usage[field]+=client.usage[field]
            if failure is None:break
            if not str(failure).startswith('API transport failure') or attempt==2:break
            time.sleep(2**attempt)
        return records,result,failure

    def complete_many(self,requests):
        cached=[self.cached(r) for r in requests]
        pending=[i for i,r in enumerate(cached) if r is None]
        if pending and not self.network_enabled:
            for record in cached:
                if record:append_json(self.output/'calls.jsonl',record)
            raise ProviderError('prefix verified; network deliberately disabled')
        outcomes={}
        if pending:
            with ThreadPoolExecutor(max_workers=self.transport['concurrency']) as pool:
                futures={i:pool.submit(self.worker,requests[i]) for i in pending}
                for i,future in futures.items():outcomes[i]=future.result()
        values=[];failure=None
        # Main ledger follows logical request order despite out-of-order network completion.
        for i,record in enumerate(cached):
            if record:
                append_json(self.output/'calls.jsonl',record);values.append(record['parsed'])
            else:
                records,value,error=outcomes[i]
                for r in records:append_json(self.output/'calls.jsonl',r)
                values.append(value)
                if error and failure is None:failure=error
        if failure:raise failure
        return values

    def complete(self,system,observation,schema,metadata):
        return self.complete_many([(system,observation,schema,metadata)])[0]


def resume(source,output,key,progress=print):
    source=Path(source);output=Path(output)
    original=json.loads((source/'manifest.json').read_text())
    environment=original['config'].get('environment')
    if original['status']!='incomplete' or environment not in ['autonomous_v05','autonomous_v06','autonomous_v07']:
        raise ValueError('Resume accepts incomplete v0.5/v0.6/v0.7 trials only')
    if environment=='autonomous_v07':
        from .autonomy_v07_runner import execute
    elif environment=='autonomous_v06':
        from .autonomy_v06_runner import execute
    else:
        from .autonomy_runner import execute
    if output.exists():raise ValueError('Resume output already exists')
    client=PrefixThenLive(source,output,original['config'],key)
    lineage={'source':str(source.resolve()),'reused_completed_responses':len(client.prefix),
             'prior_api_attempts':client.prior_attempts,'previous_resume':original.get('resume'),
             'transport':client.transport,
             'world_time_policy':'Reuse every completed response; only unresolved/new independent requests use the API. Frozen observations and seeded action order are unchanged.'}
    try:result=execute(original['config'],output,client,progress)
    finally:
        path=output/'manifest.json'
        if path.exists():
            manifest=json.loads(path.read_text());manifest['resume']=lineage;save_json(path,manifest)
    result['resume']=lineage;return result
