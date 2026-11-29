"""Preserve the analysis and the complete consumed evidence; never remove originals."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import save_json,digest
from diagnose_v12_replay import LABELS,OUT,sha


def main():
    report=json.loads((ROOT/'research/v12_replay_diagnosis_2026-10-18.json').read_text())
    frozen=json.loads((ROOT/'research/v12_frozen_protocol_2026-10-14.json').read_text())
    outputs=[]
    archive_folder=OUT/'verified-archives';archive_folder.mkdir(exist_ok=True)
    common=[ROOT/p for p in frozen['source_hashes']]
    common += [ROOT/'research/v12_frozen_protocol_2026-10-14.json',ROOT/'research/v12_replay_user_operating_context_2026-10-18.json',
               *ROOT.glob('research/v12_replay_diagnosis*2026-10-18*'),
               *[ROOT/'scripts'/name for name in ['diagnose_v12_replay.py','verify_v12_replay_diagnosis.py','render_v12_replay_diagnosis.py',Path(__file__).name]]]
    for label in LABELS:
        source=ROOT/f'runs/autonomy-v12-{label}';old=Path(str(source)+'-replay')
        files=[ROOT/p for p in report['source_preservation_before'] if '/autonomy-v12-'+label+'/' in '/'+p or '/autonomy-v12-'+label+'-replay/' in '/'+p]
        files += [old/arm/'checkpoint-24.json' for arm in ['N','I']]
        files += list(OUT.glob(label+'-*'))
        files += [ROOT/f'configs/autonomy_v12_{label[0]}_seed{label.rsplit("seed",1)[1]}.json']
        files=sorted(set(files+common))
        assert source/'calls.jsonl' in files
        inventory=[{'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256_bytes':sha(p)} for p in files]
        dest=archive_folder/f'v12-replay-diagnosis-{label}-2026-10-18.zip'
        if dest.exists():raise ValueError('Archive exists; refusing overwrite')
        with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for p in files:z.write(p,str(p.relative_to(ROOT)))
            z.writestr('diagnosis_archive_inventory.json',json.dumps({'files':inventory,
                'scope':'Original complete logical call ledger including attempts, consumed states and manifests, frozen runtime and offline diagnostics. Duplicate per-attempt worker journal files remain untouched at source and are not included.',
                'originals_removed':False,'model_api_calls_by_analysis':0,'frozen_model_changes':False},indent=2))
        with zipfile.ZipFile(dest) as z:
            assert z.testzip() is None
            for entry in inventory:
                h=hashlib.sha256()
                with z.open(entry['path']) as f:
                    for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
                assert h.hexdigest()==entry['sha256_bytes']
        parts=[]
        with dest.open('rb') as source:
            number=0
            while data:=source.read(48*1024**2):
                number+=1
                part=ROOT/'research/trace_archives'/(dest.name+f'.part{number:02}')
                if part.exists():raise ValueError('Archive part exists; refusing overwrite')
                part.write_bytes(data)
                parts.append({'path':str(part.relative_to(ROOT)),'bytes':len(data),
                              'sha256_bytes':hashlib.sha256(data).hexdigest()})
        joined=hashlib.sha256()
        for part in parts:
            with (ROOT/part['path']).open('rb') as f:
                for chunk in iter(lambda:f.read(1024*1024),b''):joined.update(chunk)
        assert joined.hexdigest()==sha(dest)
        outputs.append({'name':dest.name,'parts':parts,'total_bytes':dest.stat().st_size,
                        'reassembled_zip_sha256':joined.hexdigest(),'files':len(inventory),
                        'crc_and_every_entry_hash_verified':True,'reassembled_hash_verified':True})
        print(label,dest.stat().st_size,'bytes',len(parts),'parts',flush=True)
    for p,h in report['source_preservation_before'].items():assert sha(ROOT/p)==h
    for p,h in {**frozen['source_hashes'],**frozen['script_hashes']}.items():assert digest((ROOT/p).read_text())==h
    save_json(ROOT/'research/v12_replay_diagnosis_archive_index_2026-10-18.json',
              {'status':'verified','archives':outputs,'original_evidence_unchanged':True,'model_api_calls':0,
               'restore':'Concatenate each archives parts in listed order into a new ZIP, verify its reassembled_zip_sha256, then extract into a separate directory. Original files remain untouched.'})

if __name__=='__main__':main()
