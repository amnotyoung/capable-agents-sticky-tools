"""Run or resume the frozen v0.16 high-workload (L2=1.5, Variant E, N vs I) matrix.

    /opt/homebrew/bin/python3 scripts/run_v16_matrix.py --check
    /opt/homebrew/bin/python3 scripts/run_v16_matrix.py --matrix
    /opt/homebrew/bin/python3 scripts/run_v16_matrix.py --resume

Outputs: runs/autonomy-v16-seed<S> (and -resume<K> if continued after a transport/credit stop).
Each completed block runs strict saved-response replay first; if a host-level 5-second Seatbelt
timeout occurred, it runs recorded-timeout replay validation before compacting calls.jsonl.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_champ_mas.provider import ProviderError, digest, load_key, save_json  # noqa: E402
from ai_champ_mas.autonomy_v12_budget import Budget  # noqa: E402
from ai_champ_mas_v16.runner import (  # noqa: E402
    MATRIX_SEEDS,
    validate_config,
    run_live,
    replay,
    replay_with_recorded_timeouts,
)
from run_v12_matrix import compact  # noqa: E402

FREEZE = ROOT / "research/v16_frozen_protocol_2026-11-25.json"
STOP_SIGNALS = ("API HTTP 429", "budget exhausted", "Disk guard")
MIN_FREE_BYTES = 12 * 1024**3


def frozen_check():
    frozen = json.loads(FREEZE.read_text())
    for p, h in {**frozen["source_hashes"], **frozen["script_hashes"]}.items():
        if digest((ROOT / p).read_text()) != h:
            raise ValueError("Frozen v0.16 source changed: " + p)
    for c in frozen["configurations"]:
        validate_config(c)
        cfg_file = ROOT / f"configs/autonomy_v16_seed{c['seed']}.json"
        if digest(json.loads(cfg_file.read_text())) != digest(c):
            raise ValueError("Config file differs from freeze: " + str(c["seed"]))
    return frozen


def on_ac_power():
    text = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    return "AC Power" in text, text.strip()


def base_folder(seed):
    return ROOT / f"runs/autonomy-v16-seed{seed}"


def latest_folder(seed):
    candidates = [base_folder(seed)]
    k = 1
    while (ROOT / f"runs/autonomy-v16-seed{seed}-resume{k}").exists():
        candidates.append(ROOT / f"runs/autonomy-v16-seed{seed}-resume{k}")
        k += 1
    return candidates[-1] if candidates[-1].exists() else None


def next_resume_folder(seed):
    k = 1
    while (ROOT / f"runs/autonomy-v16-seed{seed}-resume{k}").exists():
        k += 1
    return ROOT / f"runs/autonomy-v16-seed{seed}-resume{k}"


def verify_and_compact(out):
    row = {"directory": str(out)}
    try:
        replay(out, Path(str(out) + "-replay"))
        row["strict_replay"] = "match"
    except ProviderError as error:
        if str(error) != "Replay mismatch":
            raise
        row["strict_replay"] = "mismatch"
        replay_with_recorded_timeouts(out, Path(str(out) + "-replay-recorded-timeouts"))
        row["recorded_timeout_replay"] = "match"
    compact(out)
    return row


def run_or_resume_block(c, budget, key, resume_mode=False):
    seed = c["seed"]
    source = latest_folder(seed) if resume_mode else None
    if resume_mode:
        if source is None:
            out = base_folder(seed)
        else:
            status = json.loads((source / "manifest.json").read_text()).get("status")
            if status == "completed":
                return {"seed": seed, "status": "already_completed", "directory": str(source)}
            out = next_resume_folder(seed)
    else:
        out = base_folder(seed)
        source = None
    result = run_live(
        c,
        out,
        key,
        budget,
        lambda line: print(f"[{seed}] {line}", flush=True),
        source=source,
    )
    vinfo = verify_and_compact(out)
    return {"seed": seed, "calls": result["calls"], "status": "completed", **vinfo}


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ["--check", "--matrix", "--resume"]:
        mode.add_argument(flag, action="store_true")
    parser.add_argument("--allow-battery", action="store_true", help="Allow starting on battery with caffeinate -i")
    args = parser.parse_args()

    frozen = frozen_check()
    configs = frozen["configurations"]
    ac, power = on_ac_power()
    free = shutil.disk_usage(ROOT).free
    existing = [str(latest_folder(c["seed"])) for c in configs if latest_folder(c["seed"]) is not None]
    registry = ROOT / "runs/v16_matrix_registry.json"
    budget = Budget(ROOT / "runs/v16-budget.sqlite", cap=frozen["budget_usd"], attempt_cap=frozen["maximum_attempts"])

    if args.check:
        print(
            json.dumps(
                {
                    "frozen_sources_ok": True,
                    "configurations": len(configs),
                    "parallel_blocks": frozen["parallel_blocks"],
                    "ac_power": ac,
                    "free_gib": round(free / 1024**3, 1),
                    "existing_outputs": existing,
                    "budget": budget.status(),
                    "api_key_present": bool(load_key(ROOT / ".env")),
                },
                indent=2,
            )
        )
        return

    if args.matrix and (existing or registry.exists()):
        raise ValueError("Outputs or registry exist; use --resume to continue incomplete blocks")
    if not ac and not args.allow_battery:
        raise RuntimeError("Not on AC power; connect AC power or pass --allow-battery. No request sent.")
    if free < MIN_FREE_BYTES:
        raise RuntimeError("Less than 12 GiB free; no request sent")
    key = load_key(ROOT / ".env")
    assert key, "API key unavailable"

    caf_flags = ["-i", "-s"] if ac else ["-i"]
    caffeinate = subprocess.Popen(["/usr/bin/caffeinate", *caf_flags, "-w", str(os.getpid())])
    halt, lock = threading.Event(), threading.Lock()

    def guarded(c):
        if halt.is_set():
            raise RuntimeError("Not started: an earlier block hit a credit, budget or disk stop")
        try:
            return run_or_resume_block(c, budget, key, resume_mode=args.resume)
        except Exception as error:
            if any(t in str(error) for t in STOP_SIGNALS):
                halt.set()
            raise

    state = {
        "status": "running",
        "mode": "resume" if args.resume else "matrix",
        "pid": os.getpid(),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "power": power,
        "parallel_blocks": frozen["parallel_blocks"],
        "completed": [],
        "failures": [],
        "budget_at_start": budget.status(),
    }
    reg_target = ROOT / ("runs/v16_resume_registry.json" if args.resume else "runs/v16_matrix_registry.json")
    save_json(reg_target, state)
    try:
        with ThreadPoolExecutor(max_workers=frozen["parallel_blocks"]) as pool:
            futures = {pool.submit(guarded, c): c for c in configs}
            for future in as_completed(futures):
                c = futures[future]
                with lock:
                    try:
                        state["completed"].append(future.result())
                    except Exception as error:
                        state["failures"].append(
                            {"seed": c["seed"], "type": type(error).__name__, "message": str(error)[:240]}
                        )
                        print(f"[{c['seed']}] INCOMPLETE {type(error).__name__}: {error}", flush=True)
                    state["budget"] = budget.status()
                    state["updated_at"] = datetime.now(timezone.utc).isoformat()
                    save_json(reg_target, state)
        state["status"] = "completed_pending_analysis" if not state["failures"] else "incomplete"
    finally:
        state["budget"] = budget.status()
        state["ended_at"] = datetime.now(timezone.utc).isoformat()
        save_json(reg_target, state)
        caffeinate.terminate()
    if state["failures"]:
        raise RuntimeError("Incomplete blocks retained; run with --resume after resolving transport/credit issue")


if __name__ == "__main__":
    main()
