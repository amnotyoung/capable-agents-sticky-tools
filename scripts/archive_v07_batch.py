"""Archive complete audited v0.7 traces, all resumption lineage and zero-call replays."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ai_champ_mas.provider import load_key, save_json
ROOT=Path(__file__).resolve().parents[1]


def archive(result_path, destination):
    result=json.loads(result_path.read_text())
    assert result['status']=='three_frozen_diagnostic_pairs_completed_and_replayed'
    folders=set()
    for block in result['blocks']:
        source=Path(block['directory']).resolve()
        for entry in block['lineage']:folders.add(source.parent/entry['directory'])
        assert block['replay']['states_match'] and block['replay']['model_api_calls']==0
        folders.add(Path(block['replay']['directory']).resolve())
    files={p for folder in folders for p in folder.rglob('*') if p.is_file()}
    for pattern in ['ai_champ_mas/*.py','research/education_course_2026-10-10.json','configs/*.json','prompts/*.txt',
                    'research/v07_frozen_protocol_2026-10-11.json','research/v07_external_sources_2026-10-11.json',
                    'research/v07_external_comparison_2026-10-11.json','research/v07_measurement_notes_2026-10-11.json',
                    'scripts/audit_v07_batch.py','scripts/audit_autonomy_run.py','scripts/render_v07_report.py','scripts/archive_v07_batch.py','scripts/diagnose_v07_reports.py']:
        files.update(ROOT.glob(pattern))
    key=load_key().encode();inventory=[]
    for path in sorted(files):
        relative=path.relative_to(ROOT)
        assert path.name not in ['.env','.env.local']
        data=path.read_bytes()
        if key:assert key not in data, 'Credential present: archive aborted'
        inventory.append({'path':str(relative),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
    if destination.exists():raise ValueError('Archive already exists; do not overwrite preserved traces')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(destination,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as out:
        for item in inventory:out.write(ROOT/item['path'],item['path'])
        out.writestr('archive_inventory.json',json.dumps({'files':inventory,'secret_scan_passed':True},indent=2))
    with zipfile.ZipFile(destination) as src:
        assert src.testzip() is None
        for item in inventory:assert hashlib.sha256(src.read(item['path'])).hexdigest()==item['sha256']
    result['archive']={'path':str(destination),'bytes':destination.stat().st_size,
                       'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),
                       'files':len(inventory),'crc_and_content_hashes_verified':True,'configured_api_key_absent':True,
                       'layout':'Paths relative to repository root. Unzip at repository root or inspect in an isolated folder.'}
    save_json(result_path,result)
    print(json.dumps(result['archive'],indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();archive(a.result,a.output)
