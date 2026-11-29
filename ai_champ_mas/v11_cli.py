"""Isolated v0.11 CLI; legacy dispatch and frozen code remain untouched."""
import argparse
import json
from pathlib import Path
from .autonomy_v11_runner import validate_config, preflight, run_live, replay, execute
from .provider import load_key, ProviderError, save_json
from .autonomy_v11_transport import PrefixThenLive


def resume(source, output):
    source, output = Path(source), Path(output)
    original = json.loads((source/'manifest.json').read_text())
    if original['status'] != 'incomplete' or original['config']['environment'] != 'autonomous_v11':
        raise ValueError('incomplete v0.11 source required')
    client = PrefixThenLive(source, output, original['config'], load_key())
    lineage = {'source': str(source.resolve()), 'reused_completed_responses': len(client.prefix),
               'prior_api_attempts': client.prior_attempts, 'previous_resume': original.get('resume')}
    try:
        return execute(original['config'], output, client)
    finally:
        path = output/'manifest.json'
        if path.exists():
            manifest = json.loads(path.read_text())
            manifest['resume'] = lineage
            save_json(path, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ['run', 'preflight']:
        cmd = sub.add_parser(name)
        cmd.add_argument('--config', required=True)
        if name == 'run':
            cmd.add_argument('--output', required=True)
    for name in ['resume', 'replay']:
        cmd = sub.add_parser(name)
        cmd.add_argument('source')
        cmd.add_argument('--output', required=True)
    args = parser.parse_args()
    try:
        if args.command in ['run', 'preflight']:
            c = validate_config(json.loads(Path(args.config).read_text()))
            if args.command == 'preflight':
                print(json.dumps({**preflight(c), 'api_key_present': bool(load_key()), 'network_requests': 0}, indent=2))
                return
            result = run_live(c, args.output, load_key())
        else:
            result = replay(args.source, args.output) if args.command == 'replay' else resume(args.source, args.output)
        print(json.dumps({'status': result['status'], 'calls': result['calls'], 'output': args.output}))
    except (ValueError, OSError, ProviderError) as error:
        raise SystemExit(str(error))


if __name__ == '__main__':
    main()
