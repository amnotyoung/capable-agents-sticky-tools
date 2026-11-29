"""Configuration, execution, Flex continuation and deterministic replay for v2.0.

Values the plan leaves open until the freeze (seeds, budget cap, Flex timeout and retry limits,
observation cap, parallel blocks, check thresholds) live in research/v20_freeze_inputs.json.
Nothing here supplies a default for them: an unset value stops configuration.
"""

from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess
from unittest.mock import patch

from ai_champ_mas.autonomy_v12_analysis import summarize, portfolio_assay
from ai_champ_mas.provider import ReplayClient, ProviderError, save_json, append_json, digest
from . import texts
from .society import (
    Society, ARMS, POST_JOBS_ODD, POST_JOBS_EVEN, EXTERNAL_DOUBLE_EVERY, WORKSHOP_UNITS,
    EXCHANGE_OFFSETS, EXCHANGE_FEE,
)
from .transport import SERVICE_TIER

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "research/v20_freeze_inputs.json"
VERSION = "2.0.0"
BLOCKS = 20
POST_ROUNDS = 48
CALLS_PER_SOCIETY_PERIOD = 280
MIN_SMOKE_POST_ROUNDS = 9  # the first exchange is held in post-period 9
REQUIRED_INPUTS = (
    "matrix_seeds", "smoke_seed", "smoke_post_rounds", "budget_cap_usd", "parallel_blocks",
    "flex_timeout_seconds", "flex_429_max_retries", "flex_429_backoff_seconds", "max_observation_chars",
    "staged_first_blocks",
)


def texts_hash():
    return digest({k: v for k, v in vars(texts).items() if k.isupper()})


def load_inputs(path=INPUTS):
    return json.loads(Path(path).read_text())


def missing_inputs(inputs):
    """Names of freeze inputs that are still undecided or inconsistent with the plan."""
    missing = [k for k in REQUIRED_INPUTS if inputs.get(k) is None]
    thresholds = inputs.get("manipulation_thresholds") or {}
    if thresholds.get("workshop_use_rate_min") is None:
        missing.append("manipulation_thresholds.workshop_use_rate_min")
    for group in ("champions", "alumni", "others"):
        if (thresholds.get("exchange_participation_min") or {}).get(group) is None:
            missing.append("manipulation_thresholds.exchange_participation_min." + group)
    review = inputs.get("text_neutrality_review") or {}
    if not review.get("approved") or review.get("texts_hash") != texts_hash():
        missing.append("text_neutrality_review (approval of the current wording)")
    seeds = inputs.get("matrix_seeds")
    if seeds is not None and (len(seeds) != BLOCKS or len(set(seeds)) != BLOCKS or inputs.get("smoke_seed") in seeds):
        missing.append(f"matrix_seeds ({BLOCKS} distinct seeds, none equal to smoke_seed)")
    if inputs.get("parallel_blocks") is not None and not 1 <= inputs["parallel_blocks"] <= 4:
        missing.append("parallel_blocks (1..4)")
    if inputs.get("smoke_post_rounds") is not None and inputs["smoke_post_rounds"] < MIN_SMOKE_POST_ROUNDS:
        missing.append(f"smoke_post_rounds (at least {MIN_SMOKE_POST_ROUNDS})")
    if inputs.get("staged_first_blocks") is not None and not 0 <= inputs["staged_first_blocks"] < BLOCKS:
        missing.append(f"staged_first_blocks (0..{BLOCKS - 1})")
    rule = inputs.get("staged_review_rule")
    if inputs.get("staged_first_blocks") and not (isinstance(rule, str) and rule.strip()):
        missing.append("staged_review_rule (what follows the first stage when execution checks are below the thresholds)")
    return missing


def expected_config(seed, inputs, smoke=False):
    for name in ("flex_timeout_seconds", "flex_429_max_retries", "flex_429_backoff_seconds", "max_observation_chars"):
        if inputs.get(name) is None:
            raise ValueError("Freeze input not decided: " + name)
    template = json.loads((ROOT / "configs/autonomy_v12_E_seed4101.json").read_text())
    post_rounds = inputs["smoke_post_rounds"] if smoke else POST_ROUNDS
    rotation = 0 if smoke else list(inputs["matrix_seeds"]).index(seed) % 4
    return {
        **template,
        "environment": "autonomous_v20",
        "name": f"v20-{'smoke' if smoke else 'matrix'}-seed{seed}",
        "seed": seed,
        "task_rotation": rotation,
        "post_rounds": post_rounds,
        "max_calls": CALLS_PER_SOCIETY_PERIOD * (template["pre_rounds"] + len(ARMS) * post_rounds),
        "max_observation_chars": inputs["max_observation_chars"],
        "timeout_seconds": inputs["flex_timeout_seconds"],
        "variant": "E",
        "arms": list(ARMS),
        "demand_capacity_ratio": 1.125,
        "post_jobs_per_org_period": [POST_JOBS_ODD, POST_JOBS_EVEN],
        "external_jobs_double_every": EXTERNAL_DOUBLE_EVERY,
        "workshop_units": WORKSHOP_UNITS,
        "exchange_post_periods": [k + 1 for k in EXCHANGE_OFFSETS],
        "exchange_fee": EXCHANGE_FEE,
        "service_tier": SERVICE_TIER,
        "flex_timeout_seconds": inputs["flex_timeout_seconds"],
        "flex_429_max_retries": inputs["flex_429_max_retries"],
        "flex_429_backoff_seconds": list(inputs["flex_429_backoff_seconds"]),
        "calibration": "research/v14_workload_calibration_2026-11-12.json",
    }


def validate_config(c, inputs=None):
    inputs = load_inputs() if inputs is None else inputs
    missing = missing_inputs(inputs)
    if missing:
        raise ValueError("v2.0 freeze inputs undecided: " + "; ".join(missing))
    smoke = c.get("seed") == inputs["smoke_seed"]
    if not smoke and c.get("seed") not in inputs["matrix_seeds"]:
        raise ValueError("Seed is not part of the prespecified v2.0 design")
    if c != expected_config(c["seed"], inputs, smoke=smoke):
        raise ValueError("Configuration differs from the prespecified v2.0 design")
    return c


def provenance():
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True))
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit, dirty = None, None
    return {"commit": commit, "worktree_dirty": dirty,
            "source_hashes": {str(p.relative_to(ROOT)): digest(p.read_text()) for p in source_files()}}


def source_files():
    return sorted([
        *ROOT.glob("ai_champ_mas/*.py"),
        *ROOT.glob("ai_champ_mas_v20/*.py"),
        *ROOT.glob("prompts/*.txt"),
        ROOT / "research/education_course_2026-10-10.json",
    ])


def preflight(c):
    return {
        "environment": "autonomous_v20",
        "variant": "E",
        "focal_agents": 12,
        "external_agents": 2,
        "arms": list(ARMS),
        "arm_note": "Arm I is the bundle the plan calls I_v2.",
        "demand_capacity_ratio": c["demand_capacity_ratio"],
        "post_rounds": c["post_rounds"],
        "configured_attempt_cap": c["max_calls"],
        "model": c["model"],
        "reasoning_effort": c["reasoning_effort"],
        "service_tier": c["service_tier"],
        "budget_note": "Shared persistent v2.0 ledger with a conservative Flex token-cost bound; not a provider invoice.",
    }


def execute(c, out, client, progress=print):
    out = Path(out)
    if out.exists():
        raise ValueError("Output exists; refusing overwrite")
    out.mkdir(parents=True)
    manifest = {
        "version": VERSION,
        "status": "running",
        "live_llm": client.is_live,
        "run_kind": "live_v20_champion_comparison" if client.is_live else "replay_or_fixture_not_new_evidence",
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
            save_json(folder / f"checkpoint-{w.round - w.post_start + 1}.json", w.snapshot())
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
        if getattr(client, "unbilled", None) is not None:
            manifest["unbilled_flex_429_attempts"] = client.unbilled
        save_json(out / "manifest.json", manifest)
    return manifest


def run_live(c, out, key, budget, progress=print, source=None):
    from .transport import FlexPrefixThenLive
    client = FlexPrefixThenLive(source, out, c, key, budget=budget)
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
        idx, arm_map = 0, {}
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
    counters = {"shared": 0, **{arm: 0 for arm in ARMS}}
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
