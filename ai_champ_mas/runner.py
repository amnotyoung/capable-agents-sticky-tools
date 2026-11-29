"""One shared prefix, two isolated worlds, durable checkpoints and call caps."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

from . import __version__
from .analysis import summarize, compare
from .provider import append_json, digest, save_json, OpenAIClient, ReplayClient, ProviderError
from .world import ROOT, World, TRAINING

COMPONENTS = {"training", "training_network", "alumni_lectures", "certification", "hackathon", "repository", "lab"}


def load_config(path):
    config = json.loads(Path(path).read_text())
    if config.get('environment')=='autonomous_v07':
        from .autonomy_v07_runner import validate_config
        return validate_config(config)
    if config.get('environment')=='autonomous_v06':
        from .autonomy_v06_runner import validate_config
        return validate_config(config)
    if config.get('environment')=='autonomous_v05':
        from .autonomy_runner import validate_config
        return validate_config(config)
    expected = {"name", "model", "reasoning_effort", "seed", "organizations", "staff_per_organization",
                "pre_rounds", "post_rounds", "active_rounds", "effort_per_round", "base_ai_slots_per_org",
                "lab_extra_slots_per_org", "training_slots_per_round", "hackathon_round",
                "hackathon_capacity", "components", "max_calls", "max_output_tokens",
                "max_input_chars", "timeout_seconds", "training_session_rounds", "training_cohort_count",
                "prior_champions_per_organization", "prior_certification_year", "course_year", "guest_slots_per_cohort"}
    if set(config) != expected:
        raise ValueError("Configuration fields do not match the versioned contract")
    positive = ["organizations", "staff_per_organization", "post_rounds", "effort_per_round",
                "max_calls", "max_output_tokens", "max_input_chars", "timeout_seconds", "training_cohort_count",
                "prior_certification_year", "course_year"]
    nonnegative = ["seed", "pre_rounds", "active_rounds", "base_ai_slots_per_org", "lab_extra_slots_per_org",
                   "training_slots_per_round", "hackathon_round", "hackathon_capacity",
                   "prior_champions_per_organization", "guest_slots_per_cohort"]
    for key in positive + nonnegative:
        if type(config[key]) is not int or config[key] < (1 if key in positive else 0):
            raise ValueError(f"Invalid config field: {key}")
    if (not isinstance(config["model"], str) or not config["model"].strip()
            or config["reasoning_effort"] not in ["none", "low", "medium", "high", "xhigh", "max"]):
        raise ValueError("Model and reasoning effort must be specified")
    if config["active_rounds"] > config["post_rounds"]:
        raise ValueError("Active support must fit within the post-branch horizon")
    if config["prior_champions_per_organization"] >= config["staff_per_organization"]:
        raise ValueError("Keep at least one new-course candidate per organization")
    if config["prior_certification_year"] >= config["course_year"]:
        raise ValueError("Prior certification must precede the current course")
    schedule = config["training_session_rounds"]
    if (not isinstance(schedule, list) or len(schedule) != len(TRAINING)
            or any(type(r) is not int or not 0 <= r < config["active_rounds"] for r in schedule)
            or sorted(set(schedule)) != schedule):
        raise ValueError("Training needs two distinct ordered sessions within active support")
    if (not isinstance(config["components"], list) or not set(config["components"]) <= COMPONENTS
            or len(set(config["components"])) != len(config["components"])):
        raise ValueError("Unknown or repeated institutional component")
    return config


def preflight(config):
    if config.get('environment')=='autonomous_v07':
        from .autonomy_v07_runner import preflight as autonomy_preflight
        return autonomy_preflight(config)
    if config.get('environment')=='autonomous_v06':
        from .autonomy_v06_runner import preflight as autonomy_preflight
        return autonomy_preflight(config)
    if config.get('environment')=='autonomous_v05':
        from .autonomy_runner import preflight as autonomy_preflight
        return autonomy_preflight(config)
    agents = config["organizations"] * (config["staff_per_organization"] + 1)
    staff = config["organizations"] * config["staff_per_organization"]
    prefix, post = config["pre_rounds"], config["post_rounds"]
    decisions = agents * (prefix + 2 * post)
    # Conservative upper bound ignores slot caps: at most one service call per staff-turn.
    max_service = staff * (prefix + 2 * post)
    return {"model": config["model"], "reasoning_effort": config["reasoning_effort"],
            "agents": agents, "staff": staff, "shared_prefix_rounds": prefix,
            "post_rounds_per_arm": post, "decision_calls": decisions,
            "max_additional_ai_service_calls": max_service, "max_total_calls": decisions + max_service,
            "configured_call_cap": config["max_calls"],
            "cap_can_fit_conservative_bound": config["max_calls"] >= decisions + max_service,
            "max_output_tokens_per_call": config["max_output_tokens"],
            "max_input_chars_per_call": config["max_input_chars"],
            "money_estimate": None,
            "money_note": "Call/output/input-size caps are enforced; no dollar estimate without verified unit prices. Failed requests may still be billed.",
            "nominees": config["organizations"],
            "prior_certified_staff_in_both_arms": config["organizations"] * config["prior_champions_per_organization"],
            "counterfactual": "No current-year focal intervention; earlier certified staff remain in both arms",
            "nominee_share_of_staff": config["organizations"] / staff,
            "scope": "engineering smoke test, not the 165-agent research pilot"}


def provenance():
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True))
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit, dirty = None, None
    files = [*ROOT.glob("ai_champ_mas/*.py"), *ROOT.glob("prompts/*.txt")]
    education_source = ROOT / "research/education_course_2026-10-10.json"
    if education_source.exists():
        files.append(education_source)
    return {"commit": commit, "worktree_dirty": dirty,
            "source_hashes": {str(p.relative_to(ROOT)): digest(p.read_text()) for p in sorted(files)}}


def execute(config, output, client, progress=None):
    output = Path(output)
    if output.exists():
        raise ValueError("Output directory already exists; refusing to overwrite a run")
    output.mkdir(parents=True)
    manifest = {"version": __version__, "status": "running", "live_llm": client.is_live,
                "run_kind": "live_model_smoke" if client.is_live else "replay_or_test_not_new_model_evidence",
                "started_at": datetime.now(timezone.utc).isoformat(), "config": config,
                "preflight": preflight(config), "provenance": provenance(),
                "caveat": "No real-world effect estimate. A single small run cannot establish robustness."}
    save_json(output / "manifest.json", manifest)
    world = World(config)
    summaries, finals = {}, {}

    def advance(current, arm, count):
        folder = output / arm
        folder.mkdir(exist_ok=True)
        start_event = 0 if arm == "shared" and current.round == -1 else len(current.events)
        for _ in range(count):
            current.step(client, arm)
            for event in current.events[start_event:]:
                append_json(folder / "events.jsonl", event)
            start_event = len(current.events)
            save_json(folder / "checkpoint.json", current.snapshot())
            if progress:
                label = "API calls" if client.is_live else "replayed/test responses"
                progress(f"{arm}: round {current.round} complete; {label}={client.calls}")

    try:
        advance(world, "shared", config["pre_rounds"])
        prefix = world.snapshot()
        save_json(output / "branch_point.json", prefix)
        manifest["branch_point_hash"] = digest(prefix)
        worlds = {arm: world.branch(arm == "I") for arm in ["N", "I"]}
        # Common initialization is cloned; neither arm observes the other's calls/state.
        manifest["arm_prefix_hashes"] = {arm: digest({**current.snapshot(),
            "post_start": prefix["post_start"], "components": prefix["components"]})
            for arm, current in worlds.items()}
        # Alternate which arm runs first each round to reduce systematic API-time ordering.
        for round_index in range(config["post_rounds"]):
            order = ["N", "I"] if (config["seed"] + round_index) % 2 == 0 else ["I", "N"]
            for arm in order:
                advance(worlds[arm], arm, 1)
        for arm, current in worlds.items():
            summaries[arm] = summarize(current)
            finals[arm] = digest(current.snapshot())
            save_json(output / arm / "summary.json", summaries[arm])
        save_json(output / "comparison.json", compare(summaries))
        manifest.update(status="completed", final_state_hashes=finals)
    except BaseException as error:
        manifest.update(status="incomplete", failure_type=type(error).__name__)
        # Save partial state/events even if interruption happened halfway through a round.
        partial = locals().get("worlds", {"shared": world})
        for arm, current in partial.items():
            save_json(output / f"incomplete-{arm}.json", current.snapshot())
        raise
    finally:
        manifest.update(ended_at=datetime.now(timezone.utc).isoformat(), calls=client.calls, usage=client.usage)
        save_json(output / "manifest.json", manifest)
    return manifest


def run_live(config, output, key, progress=print):
    if config.get('environment')=='autonomous_v07':
        from .autonomy_v07_runner import run_live as autonomy_live
        return autonomy_live(config,output,key,progress)
    if config.get('environment')=='autonomous_v06':
        from .autonomy_v06_runner import run_live as autonomy_live
        return autonomy_live(config,output,key,progress)
    if config.get('environment')=='autonomous_v05':
        from .autonomy_runner import run_live as autonomy_live
        return autonomy_live(config,output,key,progress)
    if Path(output).exists():
        raise ValueError("Output directory already exists")
    client = OpenAIClient(config, Path(output) / "calls.jsonl", key)
    return execute(config, output, client, progress)


def replay(source, output, progress=print):
    source = Path(source)
    original = json.loads((source / "manifest.json").read_text())
    if original['config'].get('environment')=='autonomous_v07':
        from .autonomy_v07_runner import replay as autonomy_replay
        return autonomy_replay(source,output,progress)
    if original['config'].get('environment')=='autonomous_v06':
        from .autonomy_v06_runner import replay as autonomy_replay
        return autonomy_replay(source,output,progress)
    if original['config'].get('environment')=='autonomous_v05':
        from .autonomy_runner import replay as autonomy_replay
        return autonomy_replay(source,output,progress)
    if original["status"] != "completed":
        raise ValueError("Only a completed run can be replayed")
    client = ReplayClient(source / "calls.jsonl")
    result = execute(original["config"], output, client, progress)
    if client.calls != len(client.records) or result["final_state_hashes"] != original["final_state_hashes"]:
        result["status"] = "replay_mismatch"
        save_json(Path(output) / "manifest.json", result)
        raise ProviderError("Replay final state mismatch")
    result["replay_matches"] = str(source.resolve())
    save_json(Path(output) / "manifest.json", result)
    return result
