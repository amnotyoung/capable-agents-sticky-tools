"""Fetch five public evidence PDFs, never credentials or LLM services."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    register = json.loads((ROOT / 'research/v09_initial_conditions_evidence_2026-10-12.json').read_text())
    for source in register['sources']:
        if not source.get('local_file'):
            continue
        destination = ROOT / source['local_file']
        if destination.exists():
            data = destination.read_bytes()
        else:
            request = urllib.request.Request(source['download'], headers={'User-Agent': 'AI-Champ-MAS-evidence-retrieval/0.9'})
            with urllib.request.urlopen(request, timeout=20) as response:
                data = response.read(12 * 1024 * 1024 + 1)
            if len(data) > 12 * 1024 * 1024 or not data.startswith(b'%PDF'):
                raise ValueError(f'{source["id"]}: response is oversized or not a PDF')
        if hashlib.sha256(data).hexdigest() != source['sha256']:
            raise ValueError(f'{source["id"]}: source changed; inspect before updating provenance')
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        print(source['id'], 'PDF hash verified')


if __name__ == '__main__':
    main()
