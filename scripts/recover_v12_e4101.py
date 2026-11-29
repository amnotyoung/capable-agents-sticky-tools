"""One explicitly authorized E4101 recovery; no repeat session or other target."""
from datetime import datetime,timezone
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import load_key,save_json
from ai_champ_mas.autonomy_v12_budget import Budget
from recover_v12_pairs import frozen_check,preservation_hashes,read,resume_once
REGISTRY=ROOT/'runs/v12_recovery_E4101_registry.json'
PROTOCOL='research/v12_E4101_recovery_protocol_2026-10-14.json'


def main():
    print("E4101: checking frozen sources",flush=True)
    frozen=frozen_check()
    source=ROOT/'runs/autonomy-v12-E-seed4101'
    out=ROOT/'runs/autonomy-v12-E-seed4101-resume1'
    if REGISTRY.exists() or out.exists():raise ValueError('E4101 recovery already exists; never launch twice')
    check=next(c for c in read(ROOT/'research/v12_recovery_verification_2026-10-14.json')['checks'] if Path(c['source']).name==source.name)
    assert check['reused_successful_responses']==1267 and check['new_api_calls']==0
    print('E4101: verifying preserved source hashes',flush=True)
    assert check['source_files_sha256']==preservation_hashes(source)
    print('E4101: original1267responses verified; starting one recovery',flush=True)
    m=read(source/'manifest.json')
    assert m['status']=='incomplete' and m['config']['variant']=='E' and m['config']['seed']==4101
    assert m['provenance']['source_hashes']==frozen['source_hashes']
    budget=Budget(ROOT/'runs/v12-budget.sqlite',cap=frozen['budget_usd'])
    key=load_key(ROOT/'.env');assert key,'API key unavailable'
    state={'status':'running','pid':os.getpid(),'started_at':datetime.now(timezone.utc).isoformat(),
           'targets':['E-seed4101'],'completed':[],'failures':[],'active_limit':1,
           'transport_workers_per_pair':1,'max_recovery_sessions':1,'authorization_protocol':PROTOCOL}
    save_json(REGISTRY,state)
    try:
        result=resume_once(source,out,budget,key)
        state['completed'].append({'label':'E-seed4101','variant':'E','seed':4101,
                'directory':str(out),'calls':result['calls'],'status':'completed_and_replayed'})
        state['status']='completed'
    except BaseException as error:
        state['status']='incomplete'
        state['failures'].append({'label':'E-seed4101','type':type(error).__name__,'message':str(error)[:240]})
        raise
    finally:
        path=out/'manifest.json'
        if path.exists():
            manifest=read(path)
            manifest.setdefault('resume',{'source':str(source)})['operational_recovery_protocol']=PROTOCOL
            save_json(path,manifest)
        state['updated_at']=datetime.now(timezone.utc).isoformat();state['budget']=budget.status()
        save_json(REGISTRY,state)
    # The combined finalizer resolves all completed registries after workers exit,
    # avoiding concurrent writes to the original controller's resolved-run map.

if __name__=='__main__':main()
