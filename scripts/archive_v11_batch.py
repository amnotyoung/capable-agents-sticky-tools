"""Preserve audited v0.11 raw/replayed traces in separate per-pair archives."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import load_key, save_json


def archive(folders, destination):
    files = {p for folder in folders for p in Path(folder).rglob('*') if p.is_file()}
    for pattern in ['ai_champ_mas/*.py', 'prompts/*.txt', 'configs/autonomy_v11*.json',
                    'research/education_course_2026-10-10.json', 'research/v11_frozen_protocol_2026-10-13.json',
                    'research/v11_software_validation_2026-10-13.json', 'research/v11_design_2026-10-13.json',
                    'scripts/*v11*.py', 'tests/*v11*.py', 'research/v11_software_test_log_2026-10-13.txt',
                    'runs/v11_execution.log', 'runs/v11_progress_context.json', 'research/v09_initial_conditions_evidence_2026-10-12.json']:
        files.update(ROOT.glob(pattern))
    key = load_key().encode()
    inventory = []
    for p in sorted(files):
        data = p.read_bytes()
        assert p.name not in ['.env', '.env.local']
        assert not key or key not in data, 'Archive contains configured credential; abort'
        inventory.append({'path': str(p.resolve().relative_to(ROOT)), 'bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()})
    # Keep each standard ZIP comfortably below GitHub's single-file limit.
    # Partition by conservatively estimated compressed bytes; never discard traces.
    groups, current, estimated = [], [], 0
    for entry in inventory:
        size = len(zlib.compress((ROOT/entry['path']).read_bytes(), 9))+len(entry['path'].encode())*2+1024
        if current and estimated+size > 75*1024*1024:
            groups.append(current); current=[]; estimated=0
        if size > 75*1024*1024:
            raise ValueError('A single trace exceeds the archive-part threshold; explicit chunking required')
        current.append(entry); estimated+=size
    if current: groups.append(current)
    destinations=[destination if len(groups)==1 else destination.with_name(destination.stem+f'-part{i+1:02}'+destination.suffix) for i in range(len(groups))]
    if any(d.exists() for d in destinations):
        raise ValueError('Archive exists; do not overwrite')
    destination.parent.mkdir(exist_ok=True, parents=True)
    outputs=[]
    for number,(entries,dest) in enumerate(zip(groups,destinations),1):
        with zipfile.ZipFile(dest, 'x', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for entry in entries:z.write(ROOT/entry['path'],entry['path'])
            z.writestr('archive_inventory.json',json.dumps({'files':entries,'configured_key_absent':True,'part':number,'total_parts':len(groups)},indent=2))
        with zipfile.ZipFile(dest) as z:
            assert z.testzip() is None
            for entry in entries:
                assert hashlib.sha256(z.read(entry['path'])).hexdigest()==entry['sha256']
        assert dest.stat().st_size < 90*1024*1024
        outputs.append({'path':str(dest),'bytes':dest.stat().st_size,
            'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'files':len(entries),
            'part':number,'total_parts':len(groups),'crc_and_hashes_verified':True,'configured_key_absent':True})
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result', type=Path)
    args = parser.parse_args()
    result = json.loads(args.result.read_text())
    assert result['status'] == 'three_v11_pairs_completed_audited_and_replayed'
    archives = []
    for block in result['blocks']:
        folders = [entry['directory'] for entry in block['lineage']]+[block['replay']['directory']]
        archives.extend(archive(folders, ROOT/f'research/trace_archives/autonomy-v11-seed{block["seed"]}.zip'))
    probe_folders = [x for p in result.get('probes', {}).values() for x in [p['directory'], p['replay_directory']]]
    if probe_folders:
        archives.extend(archive(probe_folders, ROOT/'research/trace_archives/autonomy-v11-capability-probes.zip'))
    result['archives'] = archives
    save_json(args.result, result)
    print(json.dumps(archives, indent=2))


if __name__ == '__main__':
    main()
