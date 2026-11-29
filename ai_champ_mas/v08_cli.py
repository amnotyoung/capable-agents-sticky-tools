"""Separate v0.8 entry point keeps the frozen legacy dispatcher untouched."""
import argparse
import json
from pathlib import Path
from .autonomy_v08_runner import validate_config,preflight,run_live,replay,execute
from .provider import load_key,ProviderError,save_json
from .resume import PrefixThenLive


def resume(source,output):
    source=Path(source);output=Path(output);original=json.loads((source/'manifest.json').read_text())
    if original['status']!='incomplete' or original['config']['environment']!='autonomous_v08':raise ValueError('Incomplete v0.8 source required')
    if output.exists():raise ValueError('Output already exists')
    client=PrefixThenLive(source,output,original['config'],load_key())
    lineage={'source':str(source.resolve()),'reused_completed_responses':len(client.prefix),'prior_api_attempts':client.prior_attempts,
             'previous_resume':original.get('resume'),'transport':client.transport}
    try:return execute(original['config'],output,client)
    finally:
        path=output/'manifest.json'
        if path.exists():
            m=json.loads(path.read_text());m['resume']=lineage;save_json(path,m)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    for name in ['run','preflight']:
        cmd=sub.add_parser(name);cmd.add_argument('--config',required=True)
        if name=='run':cmd.add_argument('--output',required=True)
    for name in ['replay','resume']:
        cmd=sub.add_parser(name);cmd.add_argument('source');cmd.add_argument('--output',required=True)
    a=p.parse_args()
    try:
        if a.command in ['run','preflight']:
            c=validate_config(json.loads(Path(a.config).read_text()))
            if a.command=='run':m=run_live(c,a.output,load_key())
            else:
                print(json.dumps({**preflight(c),'api_key_present':bool(load_key()),'network_requests':0},indent=2));return
        else:m=replay(a.source,a.output) if a.command=='replay' else resume(a.source,a.output)
        print(json.dumps({'status':m['status'],'calls':m['calls'],'output':a.output},indent=2))
    except (ValueError,OSError,ProviderError) as e:raise SystemExit(str(e))

if __name__=='__main__':main()
