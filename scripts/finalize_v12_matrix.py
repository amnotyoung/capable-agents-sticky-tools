"""Finish the already-running authorized matrix; no model calls or behavior changes."""
from datetime import datetime,timezone
import argparse
import os
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import zipfile
import zlib
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import save_json,load_key,digest
from ai_champ_mas.autonomy_v12_budget import Budget
STATUS=ROOT/'research/v12_execution_status_2026-10-14.json'


def update(stage,**kwargs):
    old=json.loads(STATUS.read_text()) if STATUS.exists() else {}
    old.update(stage=stage,updated_at=datetime.now(timezone.utc).isoformat(),**kwargs)
    save_json(STATUS,old)


def archive_pair(folders,label,key):
    files=sorted(p for folder in folders for p in folder.rglob('*') if p.is_file())
    entries=[];groups=[];estimate=0
    for p in files:
        data=p.read_bytes()
        if key:assert key not in data,'Configured secret in an output; archive stopped'
        if p.name=='transport-records.jsonl.gz' and key:
            tail=b''
            with gzip.open(p,'rb') as handle:
                while chunk:=handle.read(1024*1024):
                    assert key not in tail+chunk,'Configured secret in transport; archive stopped'
                    tail=(tail+chunk)[-len(key):]
        entry={'path':str(p.relative_to(ROOT)),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
        size=len(zlib.compress(data,6))+2048
        if size>75*1024**2:raise RuntimeError('Single-file archive bound exceeded; original retained')
        if entries and estimate+size>75*1024**2:groups.append(entries);entries=[];estimate=0
        entries.append(entry);estimate+=size
    if entries:groups.append(entries)
    outputs=[]
    for n,entries in enumerate(groups,1):
        dest=ROOT/f'research/trace_archives/autonomy-v12-{label}-part{n:02}.zip'
        if not dest.exists():
            tmp=dest.with_suffix('.partial')
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
                for e in entries:z.write(ROOT/e['path'],e['path'])
                z.writestr('archive_inventory.json',json.dumps({'files':entries,'configured_key_absent':True}))
            tmp.replace(dest)
        with zipfile.ZipFile(dest) as z:
            assert z.testzip() is None
            for e in entries:assert hashlib.sha256(z.read(e['path'])).hexdigest()==e['sha256']
        assert dest.stat().st_size<90*1024**2
        outputs.append({'path':str(dest.relative_to(ROOT)),'bytes':dest.stat().st_size,
                        'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'files':len(entries),'verified':True})
    return outputs


def merge_recovery_registries(registries):
    if not registries:return None
    completed={};failures=[];active_pids=[];targets=[]
    for r in registries:
        for row in r['completed']:completed[(row['variant'],row['seed'])]=row
        failures.extend(r['failures']);targets.extend(r['targets'])
        if r['status']=='running':active_pids.append(r['pid'])
    return {'status':'running' if active_pids else ('incomplete' if failures else 'completed'),
            'completed':list(completed.values()),'failures':failures,
            'active_pids':active_pids,'targets':list(dict.fromkeys(targets)),
            'registries':registries}


def completion_view(dispatch, recovery=None):
    completed={(r['variant'],r['seed']):r for r in dispatch['completed']}
    if recovery:
        for row in recovery['completed']:completed[(row['variant'],row['seed'])]=row
    outstanding=[r for r in dispatch['failures'] if (r['variant'],r['seed']) not in completed]
    active=dispatch['status']=='running' or bool(recovery and recovery['status']=='running')
    return {'completed_pairs':len(completed),'outstanding_failures':outstanding,
            'recovery_failures':recovery.get('failures',[]) if recovery else [],
            'recovery_active':bool(recovery and recovery['status']=='running'),
            'all_complete':len(completed)==40 and not outstanding and not active,
            'still_active':active}


def recovery_archive_folders(folder):
    folders=[];current=Path(folder)
    while current is not None:
        if current in folders:raise ValueError('Cycle in resume lineage')
        folders.append(current)
        replay=Path(str(current)+'-replay')
        if replay.exists():folders.append(replay)
        m=json.loads((current/'manifest.json').read_text())
        parent=m.get('resume',{}).get('source');current=Path(parent) if parent else None
    return folders


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--runner-pid',type=int,required=True);args=parser.parse_args()
    start=datetime.now(timezone.utc).isoformat()
    progress=ROOT/'runs/v12_progress_context.json'
    update('waiting_for_matrix',postprocessor_started_at=start,complete=False)
    while True:
        s=json.loads(progress.read_text())
        registry_paths=[ROOT/'runs/v12_recovery_registry.json',ROOT/'runs/v12_recovery_E4101_registry.json']
        recovery=merge_recovery_registries([json.loads(p.read_text()) for p in registry_paths if p.exists()])
        view=completion_view(s,recovery)
        budget=Budget(ROOT/'runs/v12-budget.sqlite').status()
        stage='simulation_and_recovery_running' if view['recovery_active'] else 'simulation_running'
        update(stage,completed_pairs=view['completed_pairs'],expected_pairs=40,
               failures=view['outstanding_failures'],original_failure_history=s['failures'],
               recovery=recovery,budget=budget,complete=False)
        if view['all_complete']:break
        if not view['still_active']:
            update('incomplete_simulation_retained',complete=False)
            raise RuntimeError('Unresolved cells remain; preserve evidence without replacement')
        if s['status']=='running':
            try:os.kill(args.runner_pid,0)
            except ProcessLookupError:raise RuntimeError('Runner exited without final status; retain traces')
        if view['recovery_active']:
            for pid in recovery['active_pids']:
                try:os.kill(pid,0)
                except ProcessLookupError:raise RuntimeError('Recovery exited without final status; retain traces')
        time.sleep(30)
    resolved_path=ROOT/'runs/v12_resolved_runs.json'
    resolved=json.loads(resolved_path.read_text()) if resolved_path.exists() else {}
    for row in (recovery or {}).get('completed',[]):
        resolved[f'{row["variant"]}-{row["seed"]}']=row['directory']
    save_json(resolved_path,resolved)
    frozen=json.loads((ROOT/'research/v12_frozen_protocol_2026-10-14.json').read_text())
    for p,h in frozen['source_hashes'].items():assert digest((ROOT/p).read_text())==h
    update('auditing_all_40_pairs')
    subprocess.run([sys.executable,'scripts/audit_v12_matrix.py','--output','research/live_autonomy_v12_2026-10-14.json'],cwd=ROOT,check=True)
    update('computing_prespecified_contrasts')
    subprocess.run([sys.executable,'scripts/analyze_v12_matrix.py'],cwd=ROOT,check=True)
    # Check exogenous matching across architectures, independently of N/I branching.
    for seed in range(4101,4109):
        states=[json.loads((ROOT/f'runs/autonomy-v12-{v}-seed{seed}/initial_state.json').read_text()) for v in 'ABCDE']
        for state in states[1:]:
            for field in ['agents','jobs','references','nominees','organizations']:
                assert states[0][field]==state[field],(seed,field)
    update('archiving_verified_traces')
    archives=[];key=load_key(ROOT/'.env').encode()
    for c in frozen['configurations']:
        label=f'{c["variant"]}-seed{c["seed"]}'
        folder=ROOT/f'runs/autonomy-v12-{label}'
        resolved_path=ROOT/'runs/v12_resolved_runs.json'
        resolved=json.loads(resolved_path.read_text()) if resolved_path.exists() else {}
        folder=Path(resolved.get(f'{c["variant"]}-{c["seed"]}',folder))
        archives.extend(archive_pair(recovery_archive_folders(folder),label,key))
        save_json(ROOT/'research/v12_trace_archive_index_2026-10-14.json',{'archives':archives,'complete':False})
    save_json(ROOT/'research/v12_trace_archive_index_2026-10-14.json',{'archives':archives,'complete':True,'key_scan':'configured key absent in stored and decompressed traces'})
    audit=json.loads((ROOT/'research/live_autonomy_v12_2026-10-14.json').read_text())
    budget=Budget(ROOT/'runs/v12-budget.sqlite').status()
    assert budget['attempts']==audit['calls']
    save_json(ROOT/'research/v12_validation_2026-10-14.json',{'status':'all_40_pairs_completed_audited_replayed_archived',
        'final_states_replayed':80,'checkpoints_per_arm':[24,48], 'cross_architecture_exogenous_matching':True,
        'budget':budget,'calls':audit['calls'],'estimated_usd_returned_usage':audit['estimated_usd_returned_usage'],
        'archive_parts':len(archives),'source_hashes_unchanged':True,'no_post_outcome_runtime_edits':True})
    readme=ROOT/'README.md';text=readme.read_text().replace('## v0.12 최소 모형 비교 — 실제 API 실행 중','## v0.12 최소 모형 비교 — 40쌍 실행·감사·재생 완료')
    text=text.replace('사용자의 후속 승인에 따라 최소 모형을 별도 버전으로 구현하고 실제 API 실행을 시작했습니다.',
        f'**40쌍·80개 사회의 실행과 정확 재생·전체 감사를 완료했습니다.** API 시도 {audit["calls"]:,}회, 반환 토큰 기준 비용 추정 USD{audit["estimated_usd_returned_usage"]:.3f}입니다. [결과 보고서](research/v12_results_2026-10-14.html) · [전체 대비](research/v12_contrasts_2026-10-14.json) · [검증](research/v12_validation_2026-10-14.json).\n\n사용자의 후속 승인에 따라 최소 모형을 별도 버전으로 구현했습니다.')
    text=text.replace('마지막 실행 후 감사·대비 집계·보고서·검증된 로그 보관이 자동으로 이어집니다.','감사·대비 집계·보고서·검증된 로그 보관까지 완료했습니다.')
    readme.write_text(text)
    update('completed_audited_replayed_archived',complete=True,budget=budget,calls=audit['calls'],
           estimated_usd_returned_usage=audit['estimated_usd_returned_usage'],
           notice='All40pairs completed, audited, exactly replayed and archived. No real-policy causal inference.',
           report='research/v12_results_2026-10-14.html',contrasts='research/v12_contrasts_2026-10-14.json')
    print(json.dumps({'status':'completed','calls':audit['calls'],'estimated_usd':audit['estimated_usd_returned_usage']}),flush=True)

if __name__=='__main__':
    try:main()
    except BaseException as e:
        update('postprocessing_stopped',complete=False,failure_type=type(e).__name__,failure_message=str(e)[:240])
        raise
