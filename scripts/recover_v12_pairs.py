"""Operational recovery only: preserve frozen worlds, requests and all valid answers."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import canonical,digest,load_key,save_json,ProviderError
from ai_champ_mas.autonomy_v12_runner import execute,replay,validate_config
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.autonomy_v12_budget import Budget
from run_v12_matrix import compact
TARGETS=['B-seed4101','B-seed4102','C-seed4101']
REGISTRY=ROOT/'runs/v12_recovery_registry.json'


def read(path):return json.loads(Path(path).read_text())

def frozen_check():
    frozen=read(ROOT/'research/v12_frozen_protocol_2026-10-14.json')
    for p,h in {**frozen['source_hashes'],**frozen['script_hashes']}.items():
        if digest((ROOT/p).read_text())!=h:raise ValueError('Frozen source changed: '+p)
    return frozen


def attempts(source):
    result={};folder=Path(source)
    while folder is not None:
        m=read(folder/'manifest.json')
        for path in [folder/'calls.jsonl',*sorted((folder/'network_attempts').glob('*.jsonl'))]:
            if not path.exists():continue
            for line in path.read_text().splitlines():
                row=json.loads(line);n=row['call']
                if n in result and result[n]['request_hash']!=row['request_hash']:
                    raise ValueError('Attempt identity changed across lineage')
                if n not in result or row.get('record_type')=='result':result[n]=row
        parent=m.get('resume',{}).get('source');folder=Path(parent) if parent else None
    return result


def recovery_counts(rows):
    grouped=defaultdict(list)
    for row in rows.values():grouped[canonical(row['metadata'])].append(row)
    unresolved=[];http_counts={}
    for identity,group in grouped.items():
        http_counts[identity]=sum(r.get('status')=='http_error' and r.get('http_status')==520 for r in group)
        if any('parsed' in r for r in group):continue
        group.sort(key=lambda r:r['call'])
        last=group[-1]
        transport=sum(r.get('status')=='transport_error' or r.get('status')=='http_error' and r.get('http_status')==520 for r in group)
        syntax=sum(r.get('status')=='invalid_response' for r in group)
        if last.get('status')!='http_error' or last.get('http_status')!=520:
            raise ValueError('Unresolved response is not a recoverable HTTP520')
        if len(group)>=4 or transport>=3 or syntax>=2:
            raise ValueError('Original per-request retry limit exhausted')
        unresolved.append({'metadata':last['metadata'],'prior_attempts':len(group),'prior_network_failures':transport})
    if not unresolved:raise ValueError('No unresolved HTTP520 request to resume')
    return unresolved,http_counts


def preservation_hashes(source):
    files=[p for p in Path(source).rglob('*') if p.is_file()]
    return {str(p.relative_to(source)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def verify_prefix(source,out,budget):
    source,out=Path(source),Path(out);m=read(source/'manifest.json');c=validate_config(m['config'])
    if m['status']!='incomplete':raise ValueError('Incomplete source required')
    unresolved,_=recovery_counts(attempts(source))
    before=preservation_hashes(source)
    client=PrefixThenLive(source,out,c,'',network_enabled=False,budget=budget)
    client.is_live=False
    try:execute(c,out,client,progress=None)
    except ProviderError as error:
        if str(error)!='prefix verified; network deliberately disabled':raise
    else:raise AssertionError('Expected stop at first unresolved request')
    if client.calls!=client.prior_attempts or client.position!=len(client.cache):
        raise AssertionError('Prefix did not consume exactly the saved successful requests')
    states={}
    for path in sorted(source.glob('incomplete-*.json')):
        other=out/path.name
        if not other.exists() or digest(read(path))!=digest(read(other)):
            raise AssertionError('Incomplete world state differs: '+path.name)
        states[path.name]=digest(read(path))
    if not states:raise AssertionError('No preserved incomplete world states')
    for arm in ['shared','N','I']:
        path=source/arm/'checkpoint.json'
        if path.exists():assert digest(read(path))==digest(read(out/arm/'checkpoint.json'))
    if before!=preservation_hashes(source):raise AssertionError('Source files changed during verification')
    result={'source':str(source.resolve()),'reused_successful_responses':client.position,'new_api_calls':0,
            'all_saved_inputs_and_schemas_match':True,'incomplete_state_hashes':states,'unresolved':unresolved,
            'source_files_sha256':before,'source_files_unchanged':True}
    save_json(out/'prefix_verification.json',result)
    return result


def resume_once(source,out,budget,key):
    source,out=Path(source),Path(out);m=read(source/'manifest.json');c=validate_config(m['config'])
    _,http_counts=recovery_counts(attempts(source))
    client=PrefixThenLive(source,out,c,key,budget=budget)
    # This only tightens network retry accounting. The frozen worker never
    # recognized HTTP520 as a retry class; on manual recovery count it against
    # the SAME two-transport-retry limit rather than granting a new allowance.
    for identity,count in http_counts.items():client.prior_request_stats[identity]['transport']+=count
    client.transport.update(concurrency=1,http520_counts_against_transport_retry_limit=True,
        recovery_scope='Exact saved requests/answers; no model, prompt, world, outcome or agent-budget change')
    before=preservation_hashes(source)
    prefix=client.prior_attempts
    lineage={'source':str(source.resolve()),'prior_api_attempts':prefix,'reused_completed_responses':len(client.cache),
             'operational_recovery_protocol':'research/v12_recovery_protocol_2026-10-14.json'}
    try:
        result=execute(c,out,client,lambda line:print(f'[{out.name}] {line}',flush=True))
    finally:
        path=out/'manifest.json'
        if path.exists():
            saved=read(path);saved['resume']=lineage;save_json(path,saved)
        assert before==preservation_hashes(source),'Original evidence modified'
    restored=Path(str(out)+'-replay');replay(out,restored,progress=None)
    compact(out)
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--verify-only',action='store_true');args=parser.parse_args()
    frozen=frozen_check()
    budget=Budget(ROOT/'runs/v12-budget.sqlite',cap=frozen['budget_usd'])
    if args.verify_only:
        reports=[]
        for label in TARGETS:
            source=ROOT/f'runs/autonomy-v12-{label}'
            if read(source/'manifest.json')['provenance']['source_hashes']!=frozen['source_hashes']:raise ValueError('Source provenance mismatch')
            out=ROOT/f'runs/v12-prefix-check-{label}'
            reports.append(verify_prefix(source,out,budget))
            print(label,reports[-1]['reused_successful_responses'],'saved responses verified; zero new API calls',flush=True)
        save_json(ROOT/'research/v12_recovery_verification_2026-10-14.json',{'status':'all_requested_prefixes_verified','checks':reports})
        return
    checks=[c for c in read(ROOT/'research/v12_recovery_verification_2026-10-14.json')['checks']
            if Path(c['source']).name in ['autonomy-v12-'+label for label in TARGETS]]
    assert len(checks)==len(TARGETS)
    for check in checks:
        assert check['source_files_sha256']==preservation_hashes(Path(check['source']))
    key=load_key(ROOT/'.env');assert key,'API key unavailable'
    if REGISTRY.exists():raise ValueError('Recovery registry exists; inspect before continuing')
    state={'status':'running','started_at':datetime.now(timezone.utc).isoformat(),'pid':__import__('os').getpid(),
           'targets':TARGETS,'completed':[],'failures':[],'active_limit':3,'transport_workers_per_pair':1,
           'iterations':{},'outputs':{}}
    save_json(REGISTRY,state)
    def run(label):
        source=ROOT/f'runs/autonomy-v12-{label}'
        out=ROOT/f'runs/autonomy-v12-{label}-resume1'
        result=resume_once(source,out,budget,key)
        return {'label':label,'variant':result['config']['variant'],'seed':result['config']['seed'],
                'directory':str(out),'calls':result['calls'],'status':'completed_and_replayed'}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(run,label):label for label in TARGETS}
        for future in as_completed(futures):
            label=futures[future]
            try:
                row=future.result();state['completed'].append(row)
                resolved_path=ROOT/'runs/v12_resolved_runs.json'
                resolved=read(resolved_path) if resolved_path.exists() else {}
                resolved[f'{row["variant"]}-{row["seed"]}']=row['directory'];save_json(resolved_path,resolved)
            except Exception as error:
                state['failures'].append({'label':label,'type':type(error).__name__,'message':str(error)[:240]})
            state['updated_at']=datetime.now(timezone.utc).isoformat();state['budget']=budget.status();save_json(REGISTRY,state)
    state['status']='completed' if len(state['completed'])==len(TARGETS) else 'incomplete'
    save_json(REGISTRY,state)
    if state['status']!='completed':raise RuntimeError('Recovery incomplete; do not silently replace cells')

if __name__=='__main__':main()
