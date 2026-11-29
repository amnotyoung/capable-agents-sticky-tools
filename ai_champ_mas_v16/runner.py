"""Runner, exact-prefix continuation, and deterministic replay for v0.16."""

from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess
from unittest.mock import patch

from ai_champ_mas.autonomy_v12_analysis import summarize, portfolio_assay
from ai_champ_mas.provider import ReplayClient, ProviderError, save_json, append_json, digest
from .society import Society, ARMS, POST_JOBS_PER_ORG_PERIOD

ROOT = Path(__file__).resolve().parents[1]
BLOCKS = 8
MATRIX_SEEDS = range(4501, 4501 + BLOCKS)
POST_ROUNDS = 48
CALLS_PER_SOCIETY_PERIOD = 280


def expected_config(seed):
    template = json.loads((ROOT / "configs/autonomy_v12_E_seed4101.json").read_text())
    return {
        **template,
        "environment": "autonomous_v16",
        "name": f"highload-E-seed{seed}",
        "seed": seed,
        "task_rotation": (seed - 4501) % 4,
        "post_rounds": POST_ROUNDS,
        "max_calls": CALLS_PER_SOCIETY_PERIOD * (template["pre_rounds"] + len(ARMS) * POST_ROUNDS),
        "variant": "E",
        "arms": list(ARMS),
        "post_jobs_per_org_period": POST_JOBS_PER_ORG_PERIOD,
        "demand_capacity_ratio": 1.5,
        "calibration": "research/v14_workload_calibration_2026-11-12.json",
    }


def validate_config(c):
    if c.get("seed") not in MATRIX_SEEDS or c != expected_config(c["seed"]):
        raise ValueError("Configuration differs from the prespecified v0.16 design")
    return c


def provenance():
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True))
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit, dirty = None, None
    files = [
        *ROOT.glob("ai_champ_mas/*.py"),
        *ROOT.glob("ai_champ_mas_v16/*.py"),
        *ROOT.glob("prompts/*.txt"),
        ROOT / "research/education_course_2026-10-10.json",
    ]
    return {
        "commit": commit,
        "worktree_dirty": dirty,
        "source_hashes": {str(p.relative_to(ROOT)): digest(p.read_text()) for p in sorted(files)},
    }


def preflight(c):
    return {
        "environment": "autonomous_v16",
        "variant": "E",
        "focal_agents": 12,
        "external_agents": 2,
        "arms": list(ARMS),
        "post_jobs_per_org_period": c["post_jobs_per_org_period"],
        "demand_capacity_ratio": c["demand_capacity_ratio"],
        "post_rounds": c["post_rounds"],
        "configured_attempt_cap": c["max_calls"],
        "model": c["model"],
        "reasoning_effort": c["reasoning_effort"],
        "budget_note": "Shared persistent v0.16 ledger with a conservative token-cost bound; not a provider invoice.",
    }


def execute(c, out, client, progress=print):
    out = Path(out)
    if out.exists():
        raise ValueError("Output exists; refusing overwrite")
    out.mkdir(parents=True)
    manifest = {
        "version": "0.16.0",
        "status": "running",
        "live_llm": client.is_live,
        "run_kind": "live_highload_champion_comparison" if client.is_live else "replay_or_fixture_not_new_evidence",
        "config": c,
        "transport": getattr(client, "transport", None),
        "preflight": preflight(c),
        "provenance": provenance(),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    save_json(out / "manifest.json", manifest)
    world, worlds = Society(c), {}
    save_json(out / "initial_state.json", world.snapshot())

    def advance(w, arm):
        folder = out / arm
        folder.mkdir(exist_ok=True)
        start = 0 if arm == "shared" and w.round == -1 else len(w.events)
        if client.is_live and shutil.disk_usage(out).free < 3 * 1024**3:
            raise ProviderError("Disk guard reached; no new model request sent")
        w.step(client, arm)
        for event in w.events[start:]:
            append_json(folder / "events.jsonl", event)
        save_json(folder / "checkpoint.json", w.snapshot())
        if arm != "shared" and w.round - w.post_start + 1 in (24, 48):
            h = w.round - w.post_start + 1
            save_json(folder / f"checkpoint-{h}.json", w.snapshot())
        if progress:
            open_jobs = sum(j["status"] == "open" for j in w.jobs.values())
            progress(f"{arm}: period {w.round} complete; calls={client.calls}; artifacts={len(w.artifacts)}; open={open_jobs}")
        manifest.update(calls=client.calls, usage=client.usage)
        save_json(out / "manifest.json", manifest)

    try:
        for _ in range(c["pre_rounds"]):
            advance(world, "shared")
        prefix = world.snapshot()
        save_json(out / "branch_point.json", prefix)
        manifest["branch_point_hash"] = digest(prefix)
        manifest["nominees"] = list(world.nominees)
        worlds = {arm: world.branch_arm(arm) for arm in ARMS}
        for i in range(c["post_rounds"]):
            k = (i + c["seed"]) % len(ARMS)
            for arm in ARMS[k:] + ARMS[:k]:
                advance(worlds[arm], arm)
        for arm, w in worlds.items():
            save_json(out / arm / "summary.json", summarize(w))
            save_json(out / arm / "portfolio_assay.json", portfolio_assay(w))
        manifest.update(
            status="completed",
            final_state_hashes={arm: digest(w.snapshot()) for arm, w in worlds.items()},
        )
    except BaseException as error:
        manifest.update(status="incomplete", failure_type=type(error).__name__, failure_message=str(error)[:240])
        for arm, w in (worlds or {"shared": world}).items():
            save_json(out / f"incomplete-{arm}.json", w.snapshot())
        raise
    finally:
        manifest.update(calls=client.calls, usage=client.usage, ended_at=datetime.now(timezone.utc).isoformat())
        save_json(out / "manifest.json", manifest)
    return manifest


def run_live(c, out, key, budget, progress=print, source=None):
    from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
    client = PrefixThenLive(source, out, c, key, budget=budget)
    lineage = None
    if source is not None:
        lineage = {
            "source": str(Path(source).resolve()),
            "prior_api_attempts": client.prior_attempts,
            "reused_completed_responses": len(client.cache),
        }
    try:
        return execute(c, out, client, progress)
    finally:
        if lineage is not None and (Path(out) / "manifest.json").exists():
            saved = json.loads((Path(out) / "manifest.json").read_text())
            saved["resume"] = lineage
            save_json(Path(out) / "manifest.json", saved)


def replay(source, out, progress=None):
    source = Path(source)
    original = json.loads((source / "manifest.json").read_text())
    if original["status"] != "completed":
        raise ValueError("completed source required")
    client = ReplayClient(source / "calls.jsonl")
    result = execute(original["config"], out, client, progress)
    if client.calls != len(client.records) or result["final_state_hashes"] != original["final_state_hashes"]:
        result["status"] = "replay_mismatch"
        save_json(Path(out) / "manifest.json", result)
        raise ProviderError("Replay mismatch")
    result["replay_matches"] = str(source.resolve())
    save_json(Path(out) / "manifest.json", result)
    return result


def recorded_timeouts(source):
    """Collect host-dependent execution_timeout occurrences by arm and invocation index."""
    source = Path(source)
    timeouts = {}
    for arm in ("shared", *ARMS):
        ev_file = source / arm / "events.jsonl"
        if not ev_file.exists():
            continue
        idx = 0
        arm_map = {}
        for line in ev_file.read_text().splitlines():
            e = json.loads(line)
            if e["kind"] == "code_execution":
                if e["result"].get("error") == "execution_timeout":
                    arm_map[idx] = e["result"]
                idx += 1
            elif e["kind"] == "artifact_tested":
                for r in e.get("results", []):
                    if r.get("error") == "execution_timeout":
                        arm_map[idx] = {"ok": False, "error": "execution_timeout", "executed": []}
                    idx += 1
        timeouts[arm] = arm_map
    return timeouts


def replay_with_recorded_timeouts(source, out, progress=None):
    """Fallback deterministic replay substituting ONLY recorded host execution_timeout returns."""
    source = Path(source)
    original = json.loads((source / "manifest.json").read_text())
    if original["status"] != "completed":
        raise ValueError("completed source required")
    timeouts = recorded_timeouts(source)
    counters = {"shared": 0, "N": 0, "I": 0}
    real_execute = Society.execute

    def patched_execute(self, key, payload, allowed):
        arm = self.arm_label or "shared"
        idx = counters[arm]
        counters[arm] += 1
        if idx in timeouts.get(arm, {}):
            return dict(timeouts[arm][idx])
        return real_execute(self, key, payload, allowed)

    client = ReplayClient(source / "calls.jsonl")
    with patch.object(Society, "execute", patched_execute):
        result = execute(original["config"], out, client, progress)
    if client.calls != len(client.records) or result["final_state_hashes"] != original["final_state_hashes"]:
        result["status"] = "replay_mismatch"
        save_json(Path(out) / "manifest.json", result)
        raise ProviderError("Recorded-timeout replay mismatch")
    result["recorded_timeout_replay_matches"] = str(source.resolve())
    save_json(Path(out) / "manifest.json", result)
    return result
