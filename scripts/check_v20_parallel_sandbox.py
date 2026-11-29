"""Offline check that sandboxed tool execution does not time out under parallel load. No model/API call.

    /opt/homebrew/bin/python3 scripts/check_v20_parallel_sandbox.py --workers 4

The matrix runs parallel_blocks blocks at once, and each block executes agent-written tools in the
macOS sandbox with a five-second wall-clock limit. A timeout there depends on the host, not on the
agents, and changes outcomes. This script runs the same sandbox concurrently from the given number of
workers and reports timeouts and the slowest execution. Use the largest worker count (at most 4) with
zero timeouts as parallel_blocks in research/v20_freeze_inputs.json.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import platform
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_champ_mas.autonomy_v10_data import make_request, score  # noqa: E402
from ai_champ_mas.sandbox import execute_python  # noqa: E402

TOOL = """def solve(payload):
    best = {}
    for line in payload['files']['briefing-notes.txt'].split('\\n'):
        source = line[1:line.index(']')]
        project = line.split('Project ')[1].split(';')[0]
        revision = int(line.split('revision ')[1].split(';')[0])
        status = line.split('status ')[1].split('.')[0]
        team = line.split('responsible team is ')[1].split('.')[0]
        due = line.split('due date is ')[1].rstrip('.')
        if status == 'approved' and revision > best.get(project, (0, ''))[0]:
            best[project] = (revision, due + '|' + team + '|' + source)
    return {'answers': {k: v[1] for k, v in best.items()}}
"""


def one_worker(index, rounds):
    rows = []
    for k in range(rounds):
        job = make_request(7000 + index, k, "org0", "document_brief")
        started = time.monotonic()
        result = execute_python("tool", {"tool": TOOL}, {**job["payload"], "dictionary": None})
        seconds = time.monotonic() - started
        correct = bool(result.get("ok")) and score(job, result.get("value"))["correct"]
        rows.append((seconds, result.get("error"), correct))
    return rows


def run(workers, rounds):
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [row for part in pool.map(lambda i: one_worker(i, rounds), range(workers)) for row in part]
    seconds = sorted(r[0] for r in rows)
    errors = {}
    for _, error, _ in rows:
        if error:
            errors[error] = errors.get(error, 0) + 1
    return {
        "workers": workers, "executions": len(rows), "wall_seconds": round(time.monotonic() - started, 1),
        "execution_timeouts": errors.get("execution_timeout", 0), "other_errors": {k: v for k, v in errors.items() if k != "execution_timeout"},
        "incorrect_results": sum(not r[2] for r in rows),
        "median_seconds": round(seconds[len(seconds) // 2], 3), "max_seconds": round(seconds[-1], 3),
        "limit_seconds": 5,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, required=True, help="Candidate parallel_blocks (1..4)")
    parser.add_argument("--rounds", type=int, default=60, help="Executions per worker")
    args = parser.parse_args()
    report = {"host": {"machine": platform.machine(), "python": platform.python_version()},
              "at_candidate": run(args.workers, args.rounds),
              "at_double_load": run(2 * args.workers, args.rounds)}
    clean = lambda r: r["execution_timeouts"] == 0 and not r["other_errors"] and r["incorrect_results"] == 0  # noqa: E731
    report["candidate_passes"] = clean(report["at_candidate"])
    report["margin_passes_at_double_load"] = clean(report["at_double_load"])
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
