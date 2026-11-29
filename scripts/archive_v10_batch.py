"""Preserve audited v0.10 raw/replayed traces in separate per-pair archives."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import load_key, save_json


def archive(folders, destination):
    files = {p for folder in folders for p in Path(folder).rglob('*') if p.is_file()}
    for pattern in ['ai_champ_mas/*.py', 'prompts/*.txt', 'configs/autonomy_v10*.json',
                    'research/education_course_2026-10-10.json', 'research/v10_frozen_protocol_2026-10-13.json',
                    'research/v10_software_validation_2026-10-13.json', 'research/v10_design_2026-10-13.json',
                    'scripts/*v10*.py', 'tests/*v10*.py', 'research/v09_initial_conditions_evidence_2026-10-12.json']:
        files.update(ROOT.glob(pattern))
    key = load_key().encode()
    inventory = []
    for p in sorted(files):
        data = p.read_bytes()
        assert p.name not in ['.env', '.env.local']
        assert not key or key not in data, 'Archive contains configured credential; abort'
        inventory.append({'path': str(p.resolve().relative_to(ROOT)), 'bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()})
    if destination.exists():
        raise ValueError('Archive exists; do not overwrite')
    destination.parent.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for entry in inventory:
            z.write(ROOT/entry['path'], entry['path'])
        z.writestr('archive_inventory.json', json.dumps({'files': inventory, 'configured_key_absent': True}, indent=2))
    with zipfile.ZipFile(destination) as z:
        assert z.testzip() is None
        for entry in inventory:
            assert hashlib.sha256(z.read(entry['path'])).hexdigest() == entry['sha256']
    return {'path': str(destination), 'bytes': destination.stat().st_size,
            'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(), 'files': len(inventory),
            'crc_and_hashes_verified': True, 'configured_key_absent': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result', type=Path)
    args = parser.parse_args()
    result = json.loads(args.result.read_text())
    assert result['status'] == 'three_v10_pairs_completed_audited_and_replayed'
    archives = []
    for block in result['blocks']:
        folders = [entry['directory'] for entry in block['lineage']]+[block['replay']['directory']]
        archives.append(archive(folders, ROOT/f'research/trace_archives/autonomy-v10-seed{block["seed"]}.zip'))
    probe_folders = [x for p in result.get('probes', {}).values() for x in [p['directory'], p['replay_directory']]]
    if probe_folders:
        archives.append(archive(probe_folders, ROOT/'research/trace_archives/autonomy-v10-capability-probes.zip'))
    result['archives'] = archives
    save_json(args.result, result)
    print(json.dumps(archives, indent=2))


if __name__ == '__main__':
    main()
