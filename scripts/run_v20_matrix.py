"""Check, smoke-test, run or resume the frozen v2.0 matrix (N vs I on the Flex service tier).

    /opt/homebrew/bin/python3 scripts/run_v20_matrix.py --check     # hashes, ledger, host; no API call
    /opt/homebrew/bin/python3 scripts/run_v20_matrix.py --smoke     # paid; separate approval
    /opt/homebrew/bin/python3 scripts/run_v20_matrix.py --matrix    # paid; separate approval
    /opt/homebrew/bin/python3 scripts/run_v20_matrix.py --resume    # continue incomplete blocks

Outputs: runs/autonomy-v20-seed<S> (and -resume<K> after a stop). Every completed block is verified by
strict saved-response replay, or by recorded-timeout replay if a host sandbox timeout occurred, before
its journals are compacted. With staged_first_blocks > 0, --matrix runs only that many blocks and stops;
--matrix --continue-after-review runs the rest.

The smoke block reports mechanical facts only. It prints no reuse, participation or workshop-use number.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_champ_mas.provider import ProviderError, digest, load_key, save_json  # noqa: E402
from ai_champ_mas_v20.runner import (  # noqa: E402
    validate_config, run_live, replay, replay_with_recorded_timeouts,
)
from ai_champ_mas_v20.transport import FlexBudget, SERVICE_TIER  # noqa: E402
from run_v12_matrix import compact  # noqa: E402

STOP_SIGNALS = ("API HTTP 429", "budget exhausted", "Disk guard", "unexpected model or service tier",
                "Flex capacity unavailable")
MIN_FREE_BYTES = 12 * 1024**3
LEDGER = ROOT / "runs/v20-budget.sqlite"


def frozen_protocol():
    found = sorted((ROOT / "research").glob("v20_frozen_protocol_*.json"))
    if len(found) != 1:
        raise SystemExit("Exactly one frozen v2.0 protocol is required; found %d. Run scripts/freeze_v20.py first." % len(found))
    return json.loads(found[0].read_text())


def frozen_check():
    frozen = frozen_protocol()
    for p, h in {**frozen["source_hashes"], **frozen["script_hashes"]}.items():
        if digest((ROOT / p).read_text()) != h:
            raise ValueError("Frozen v2.0 source changed: " + p)
    if digest((ROOT / frozen["plan"]).read_text()) != frozen["plan_hash"]:
        raise ValueError("Plan document changed after the freeze")
    for c in frozen["configurations"] + [frozen["smoke_configuration"]]:
        validate_config(c, frozen["inputs"])
        cfg_file = ROOT / f"configs/autonomy_v20_seed{c['seed']}.json"
        if digest(json.loads(cfg_file.read_text())) != digest(c):
            raise ValueError("Config file differs from freeze: " + str(c["seed"]))
    return frozen


def host_facts():
    try:
        macos = subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        macos = None
    return {"system": platform.system(), "machine": platform.machine(), "macos": macos,
            "python": platform.python_version(), "sandbox_exec": Path("/usr/bin/sandbox-exec").exists()}


def on_ac_power():
    try:
        text = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return False, "pmset unavailable"
    return "AC Power" in text, text.strip()


def base_folder(seed):
    return ROOT / f"runs/autonomy-v20-seed{seed}"


def latest_folder(seed):
    candidates = [base_folder(seed)]
    k = 1
    while (ROOT / f"runs/autonomy-v20-seed{seed}-resume{k}").exists():
        candidates.append(ROOT / f"runs/autonomy-v20-seed{seed}-resume{k}")
        k += 1
    return candidates[-1] if candidates[-1].exists() else None


def next_resume_folder(seed):
    k = 1
    while (ROOT / f"runs/autonomy-v20-seed{seed}-resume{k}").exists():
        k += 1
    return ROOT / f"runs/autonomy-v20-seed{seed}-resume{k}"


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


def mechanical_smoke_report(folder):
    """Transport and bookkeeping facts from the smoke block. Deliberately no behavioural outcome."""
    manifest = json.loads((folder / "manifest.json").read_text())
    report = {"status": manifest["status"], "calls": manifest.get("calls"),
              "unbilled_flex_429_attempts": manifest.get("unbilled_flex_429_attempts"), "arms": {}}
    for arm in ("N", "I"):
        row = {"external_requests_arrived": 0, "workshop_grants": 0, "exchange_events_held": 0,
               "rejected_actions": 0, "sandbox_timeouts": 0}
        for line in (folder / arm / "events.jsonl").read_text().splitlines():
            e = json.loads(line)
            kind = e["kind"]
            row["external_requests_arrived"] += kind == "service_request_arrived" and not str(e.get("org", "")).startswith("org")
            row["workshop_grants"] += kind == "workshop_effort_granted"
            row["exchange_events_held"] += kind == "exchange_held"
            row["rejected_actions"] += kind == "action_result" and not e["accepted"]
            row["sandbox_timeouts"] += kind == "code_execution" and e["result"].get("error") == "execution_timeout"
        report["arms"][arm] = row
    journal = folder / "calls.jsonl"
    if journal.exists():
        seconds, tiers, models, longest = [], set(), set(), 0
        for line in journal.read_text().splitlines():
            r = json.loads(line)
            if r.get("record_type") != "result":
                continue
            if r.get("seconds") is not None and r.get("status") == "completed":
                seconds.append(r["seconds"])
            tiers.add(str(r.get("returned_service_tier")))
            models.add(str(r.get("returned_model")))
            longest = max(longest, len(r["request"]["input"][1]["content"]))
        seconds.sort()
        report["transport"] = {
            "completed_responses": len(seconds),
            "median_seconds": seconds[len(seconds) // 2] if seconds else None,
            "p90_seconds": seconds[int(0.9 * len(seconds))] if seconds else None,
            "max_seconds": seconds[-1] if seconds else None,
            "returned_service_tiers": sorted(tiers), "returned_models": sorted(models),
            "longest_observation_chars": longest,
        }
    return report


def run_or_resume_block(c, budget, key, resume_mode=False, smoke=False):
    seed = c["seed"]
    label = "smoke" if smoke else str(seed)
    source = latest_folder(seed) if resume_mode else None
    if resume_mode and source is not None:
        if json.loads((source / "manifest.json").read_text()).get("status") == "completed":
            return {"seed": seed, "status": "already_completed", "directory": str(source)}
        out = next_resume_folder(seed)
    else:
        out, source = base_folder(seed), None
    result = run_live(c, out, key, budget, lambda line: print(f"[{label}] {line}", flush=True), source=source)
    row = {"seed": seed, "calls": result["calls"], "status": "completed",
           "unbilled_flex_429_attempts": result.get("unbilled_flex_429_attempts")}
    if smoke:
        # Read the journals before they are compacted. The smoke block never enters the analysis.
        row.update(analysis="excluded_smoke_block", mechanical=mechanical_smoke_report(out))
    return {**row, **verify_and_compact(out)}


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ["--check", "--smoke", "--matrix", "--resume"]:
        mode.add_argument(flag, action="store_true")
    parser.add_argument("--continue-after-review", action="store_true",
                        help="With --matrix and staged_first_blocks > 0: run the blocks after the first stage")
    parser.add_argument("--allow-battery", action="store_true", help="Allow starting on battery with caffeinate -i")
    args = parser.parse_args()

    frozen = frozen_check()
    configs, smoke_config = frozen["configurations"], frozen["smoke_configuration"]
    host = host_facts()
    ac, power = on_ac_power()
    free = shutil.disk_usage(ROOT).free
    existing = [str(latest_folder(c["seed"])) for c in configs if latest_folder(c["seed"]) is not None]
    budget = FlexBudget(LEDGER, cap=frozen["budget_usd"], attempt_cap=frozen["maximum_attempts"])

    if args.check:
        print(json.dumps({
            "frozen_sources_ok": True, "configurations": len(configs), "service_tier": SERVICE_TIER,
            "parallel_blocks": frozen["parallel_blocks"], "staged_first_blocks": frozen["staged_first_blocks"],
            "host": host, "ac_power": ac, "free_gib": round(free / 1024**3, 1), "existing_outputs": existing,
            "smoke_output": str(latest_folder(smoke_config["seed"])) if latest_folder(smoke_config["seed"]) else None,
            "budget": budget.status(), "api_key_present": bool(load_key(ROOT / ".env")),
        }, indent=2))
        return

    if host["system"] != "Darwin" or not host["sandbox_exec"]:
        raise RuntimeError("v2.0 runs only on macOS with /usr/bin/sandbox-exec; no request sent")
    if not ac and not args.allow_battery:
        raise RuntimeError("Not on AC power; connect AC power or pass --allow-battery. No request sent.")
    if free < MIN_FREE_BYTES:
        raise RuntimeError("Less than 12 GiB free; no request sent")
    key = load_key(ROOT / ".env")
    if not key:
        raise RuntimeError("API key unavailable; no request sent")

    caffeinate = subprocess.Popen(["/usr/bin/caffeinate", *(["-i", "-s"] if ac else ["-i"]), "-w", str(os.getpid())])
    try:
        if args.smoke:
            previous = latest_folder(smoke_config["seed"])
            if previous is not None and json.loads((previous / "manifest.json").read_text()).get("status") == "completed":
                raise ValueError("Smoke block already completed; it runs once")
            row = run_or_resume_block(smoke_config, budget, key, resume_mode=previous is not None, smoke=True)
            save_json(ROOT / "runs/v20_smoke_report.json", {**row, "host": host, "budget": budget.status()})
            print(json.dumps(row, indent=2))
            return
        run_matrix(args, frozen, configs, budget, key, host, power)
    finally:
        caffeinate.terminate()


def block_completed(seed):
    folder = latest_folder(seed)
    return folder is not None and json.loads((folder / "manifest.json").read_text()).get("status") == "completed"


def select_blocks(configs, stage, resume, continue_after_review, stage_two_started):
    """Which blocks a mode covers. A resume never starts the second stage before it was approved."""
    if resume:
        return list(configs) if (not stage or stage_two_started) else list(configs[:stage])
    if stage and continue_after_review:
        return list(configs[stage:])
    return list(configs[:stage]) if stage else list(configs)


def run_matrix(args, frozen, configs, budget, key, host, power):
    stage = frozen["staged_first_blocks"]
    stage_two_registry = ROOT / "runs/v20_matrix_registry_stage2.json"
    selected = select_blocks(configs, stage, args.resume, args.continue_after_review, stage_two_registry.exists())
    if args.matrix:
        registry = ROOT / "runs/v20_matrix_registry.json"
        if stage and args.continue_after_review:
            if not all(block_completed(c["seed"]) for c in configs[:stage]):
                raise ValueError("First stage is not complete; finish it (--matrix or --resume) and review it first")
            registry = stage_two_registry
        if any(latest_folder(c["seed"]) is not None for c in selected) or registry.exists():
            raise ValueError("Outputs or registry exist; use --resume to continue incomplete blocks")
    else:
        registry = ROOT / "runs/v20_resume_registry.json"

    halt, lock = threading.Event(), threading.Lock()

    def guarded(c):
        if halt.is_set():
            raise RuntimeError("Not started: an earlier block hit a credit, budget, tier or disk stop")
        try:
            return run_or_resume_block(c, budget, key, resume_mode=args.resume)
        except Exception as error:
            if any(t in str(error) for t in STOP_SIGNALS):
                halt.set()
            raise

    state = {"status": "running", "mode": "resume" if args.resume else "matrix", "pid": os.getpid(),
             "started_at": datetime.now(timezone.utc).isoformat(), "host": host, "power": power,
             "parallel_blocks": frozen["parallel_blocks"], "seeds": [c["seed"] for c in selected],
             "completed": [], "failures": [], "budget_at_start": budget.status()}
    save_json(registry, state)
    try:
        with ThreadPoolExecutor(max_workers=frozen["parallel_blocks"]) as pool:
            futures = {pool.submit(guarded, c): c for c in selected}
            for future in as_completed(futures):
                c = futures[future]
                with lock:
                    try:
                        state["completed"].append(future.result())
                    except Exception as error:
                        state["failures"].append({"seed": c["seed"], "type": type(error).__name__, "message": str(error)[:240]})
                        print(f"[{c['seed']}] INCOMPLETE {type(error).__name__}: {error}", flush=True)
                    state["budget"] = budget.status()
                    state["updated_at"] = datetime.now(timezone.utc).isoformat()
                    save_json(registry, state)
        if state["failures"]:
            state["status"] = "incomplete"
        elif stage and not stage_two_registry.exists():
            state["status"] = "first_stage_complete_awaiting_execution_check_review"
        else:
            state["status"] = "completed_pending_analysis"
    finally:
        state["budget"] = budget.status()
        state["ended_at"] = datetime.now(timezone.utc).isoformat()
        save_json(registry, state)
    if state["failures"]:
        raise RuntimeError("Incomplete blocks retained; run with --resume after resolving the stop")


if __name__ == "__main__":
    main()
