import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from .provider import load_key, ProviderError
from .runner import load_config, preflight, run_live, replay


def main():
    parser = argparse.ArgumentParser(description="AI-Champ-MAS: paired LLM-only engineering simulation")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ["preflight", "run"]:
        command = sub.add_parser(name)
        command.add_argument("--config", default="configs/smoke.json")
        if name == "run":
            command.add_argument("--output", default=None)
    command = sub.add_parser("replay")
    command.add_argument("source")
    command.add_argument("--output", required=True)
    command = sub.add_parser("report")
    command.add_argument("source")
    command = sub.add_parser("resume")
    command.add_argument("source")
    command.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        if args.command == "preflight":
            result = preflight(load_config(args.config))
            result["api_key_present"] = bool(load_key())
            result["network_requests"] = 0
        elif args.command == "run":
            folder = args.output or "runs/" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            result = run_live(load_config(args.config), folder, load_key())
            result = {"output": str(Path(folder).resolve()), "status": result["status"], "calls": result["calls"]}
        elif args.command == "replay":
            result = replay(args.source, args.output)
            result = {"status": result["status"], "replay_matches": result["replay_matches"]}
        elif args.command == "resume":
            from .resume import resume
            result = resume(args.source,args.output,load_key())
            result = {"output": str(Path(args.output).resolve()), "status": result["status"], "calls": result["calls"]}
        else:
            folder = Path(args.source)
            manifest = json.loads((folder / "manifest.json").read_text())
            if manifest["status"] != "completed":
                raise ValueError("Incomplete run: no paired outcome report is available")
            result = {"run_kind": manifest["run_kind"],
                      "comparison": json.loads((folder / "comparison.json").read_text()),
                      "arms": {arm: json.loads((folder / arm / "summary.json").read_text()) for arm in ["N", "I"]}}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, ProviderError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
