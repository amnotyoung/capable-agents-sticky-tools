"""Run the frozen 40-pair matrix once; exact-prefix recovery is explicit."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import digest,load_key,save_json
from ai_champ_mas.autonomy_v12_runner import run_live,replay,validate_config,execute
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.autonomy_v12_budget import Budget

FREEZE=ROOT/'research/v12_frozen_protocol_2026-10-14.json'

def compact(folder):
    """Lossless compressed journals, verify bytes before removing generated duplicates."""
    inventory=[]
    paths=[folder/'calls.jsonl',*sorted((folder/'network_attempts').glob('*.jsonl'))]
    destination=folder/'transport-records.jsonl.gz'
    if destination.exists():return
    with gzip.open(destination,'wt',encoding='utf-8',compresslevel=6) as out:
        for p in paths:
            if not p.exists():continue
            data=p.read_text()
            entry={'path':str(p.relative_to(folder)), 'text':data}
            out.write(json.dumps(entry,ensure_ascii=False,separators=(',',':'))+'\n')
            inventory.append({'path':entry['path'],'sha256':hashlib.sha256(data.encode()).hexdigest()})
    with gzip.open(destination,'rt',encoding='utf-8') as inp:
        restored=[{'path':e['path'],'sha256':hashlib.sha256(e['text'].encode()).hexdigest()} for line in inp for e in [json.loads(line)]]
    assert restored==inventory
    save_json(folder/'compressed_transport_inventory.json',{'files':inventory,'archive_sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'lossless_verified':True})
    for p in paths:
        if p.exists():p.unlink()
    journals=folder/'network_attempts'
    if journals.exists():journals.rmdir()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--resume-source',type=Path);parser.add_argument('--resume-output',type=Path)
    args=parser.parse_args()
    frozen=json.loads(FREEZE.read_text())
    for p,h in frozen['source_hashes'].items():assert digest((ROOT/p).read_text())==h,p
    for p,h in frozen['script_hashes'].items():assert digest((ROOT/p).read_text())==h,p
    assert digest(json.loads((ROOT/frozen['design']).read_text()))==frozen['design_hash']
    key=load_key(ROOT/'.env');assert key,'No API key configured'
    budget=Budget(ROOT/'runs/v12-budget.sqlite',cap=frozen['budget_usd'])
    if args.resume_source:
        assert args.resume_output
        original=json.loads((args.resume_source/'manifest.json').read_text());c=validate_config(original['config'])
        assert original['status']=='incomplete' and c in frozen['configurations']
        assert original['provenance']['source_hashes']==frozen['source_hashes']
        client=PrefixThenLive(args.resume_source,args.resume_output,c,key,budget=budget)
        try:result=execute(c,args.resume_output,client)
        finally:
            path=args.resume_output/'manifest.json'
            if path.exists():
                m=json.loads(path.read_text());m['resume']={'source':str(args.resume_source.resolve())};save_json(path,m)
        replay(args.resume_output,Path(str(args.resume_output)+'-replay'),progress=None)
        compact(args.resume_output)
        resolved_path=ROOT/'runs/v12_resolved_runs.json'
        resolved=json.loads(resolved_path.read_text()) if resolved_path.exists() else {}
        resolved[f'{c["variant"]}-{c["seed"]}']=str(args.resume_output.resolve())
        save_json(resolved_path,resolved)
        return
    configs=[validate_config(c) for c in frozen['configurations']]
    def folder(c):return ROOT/f'runs/autonomy-v12-{c["variant"]}-seed{c["seed"]}'
    assert not any(folder(c).exists() for c in configs),'Refuse overwrite; inspect exact-prefix recovery'
    state={'status':'running','started_at':datetime.now(timezone.utc).isoformat(),'completed':[],'failures':[]}
    path=ROOT/'runs/v12_progress_context.json';save_json(path,state)
    def pair(c):
        out=folder(c);label=f'{c["variant"]}-{c["seed"]}'
        if shutil.disk_usage(ROOT).free<3*1024**3:raise RuntimeError('Disk guard: retain traces, no request sent')
        result=run_live(c,out,key,budget,lambda line:print(f'[{label}] {line}',flush=True))
        restored=replay(out,Path(str(out)+'-replay'),progress=None)
        assert restored['final_state_hashes']==result['final_state_hashes']
        compact(out)
        return {'variant':c['variant'],'seed':c['seed'],'calls':result['calls'],'status':'completed_and_replayed','directory':str(out)}
    try:
        with ThreadPoolExecutor(max_workers=frozen['parallel_pairs']) as pool:
            pending={pool.submit(pair,c):c for c in configs}
            for future in as_completed(pending):
                c=pending[future]
                try:state['completed'].append(future.result())
                except Exception as e:
                    state['failures'].append({'variant':c['variant'],'seed':c['seed'],'type':type(e).__name__,'message':str(e)[:240]})
                    print(f'[{c["variant"]}-{c["seed"]}] INCOMPLETE {type(e).__name__}: {e}',flush=True)
                state['budget']=budget.status();state['updated_at']=datetime.now(timezone.utc).isoformat();save_json(path,state)
        state['status']='completed_pending_audit' if len(state['completed'])==40 else 'incomplete'
    finally:
        state['budget']=budget.status();state['updated_at']=datetime.now(timezone.utc).isoformat();save_json(path,state)
    if state['failures']:raise RuntimeError('Incomplete cells retained; no behavioral resampling')
if __name__=='__main__':main()
