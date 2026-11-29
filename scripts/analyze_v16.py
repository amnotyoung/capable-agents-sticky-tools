"""Prespecified v0.16 analysis (High-workload L2=1.5, Variant E, N vs I, 8 blocks).

Read-only; makes zero model/API calls. Incorporates pre-execution review amendments
(2026-11-25, prior to any live v0.16 API request).

Primary confirmatory test (P1):
  Paired difference (I - N) in verified correct completions during post-periods 9-48
  (the 40 post-support periods under identical effort budgets), exact two-sided
  sign-flip permutation test at alpha = 0.05.

Secondary confirmatory tests (Holm-adjusted over 4 contrasts, two-sided 0.05):
  S1: Cumulative verified correct completions across post-periods 1-48 (I - N)
  S2: Distinct internal actors with verified cross-author Python reuse across 1-48 (I - N)
  S3: Pre-designated trainees (nominees, 0-3 per society) with verified cross-author reuse (I - N)
  S4: Non-nominee operational staff (0-6 per society) with verified cross-author reuse (I - N),
      testing intra-agency lateral spillover beyond directly enrolled trainees.

Prespecified key descriptive indicators (reported without hypothesis-test multiplicity):
  D1: Training-effort payback period (earliest post-period p >= 9 where cumulative verified
      completions satisfy I >= N, and earliest p >= 9 sustained through period 48).
  D2: End-of-horizon open backlog at post-period 48 (N, I, and paired I - N).

Sensitivity analysis: repeats P1 and S1-S4 restricted to blocks passing strict wall-clock replay.

    /opt/homebrew/bin/python3 scripts/analyze_v16.py --output research/v16_results.json
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.tasks import seeded  # noqa: E402

ARMS = ("N", "I")
SEEDS = range(4501, 4509)
POST_START = 2

PRESPECIFIED_READINGS = {
    "I_gt_N": (
        "Under the upper-bound overload stress test (L2=1.5, accumulating backlog without staffing "
        "or priority reallocation), the bundled program package (immediate sandbox + alumnus/cohort "
        "connectivity + scheduled sessions) increased post-support operational throughput relative to N. "
        "Does not isolate instructional content from infrastructure/contact provision or generalize to typical clerical load."
    ),
    "I_lt_N": (
        "Does NOT imply the institution inherently lowers productivity; indicates that under combined "
        "training-time deductions (30 focal units) and upper-bound overload (L2=1.5), upfront throughput "
        "displacement was not recovered within the 48-period horizon (consistent with a capability trap)."
    ),
    "inconclusive": (
        "Inconclusive (NOT evidence of zero effect): the 8-block exact sign-flip design is powered (80%) "
        "only for large paired effects (standardized dz >= 1.18) and requires at least 6 non-tied blocks."
    ),
}


def resolve_block_folder(seed, root=ROOT):
    best = root / f"runs/autonomy-v16-seed{seed}"
    k = 1
    while (root / f"runs/autonomy-v16-seed{seed}-resume{k}").exists():
        best = root / f"runs/autonomy-v16-seed{seed}-resume{k}"
        k += 1
    return best if best.exists() else None


def sign_flip_p(diffs):
    nonzero = [d for d in diffs if d]
    if not nonzero:
        return 1.0
    observed = abs(sum(diffs))
    dist = Counter({0: 1})
    for d in nonzero:
        nxt = Counter()
        for s, n in dist.items():
            nxt[s + d] += n
            nxt[s - d] += n
        dist = nxt
    total = 2 ** len(nonzero)
    return sum(n for s, n in dist.items() if abs(s) >= observed) / total


def contrast(blocks, metric_key):
    diffs = [blk["I"][metric_key] - blk["N"][metric_key] for blk in blocks]
    return {
        "metric": metric_key,
        "contrast": "I-N",
        "blocks": len(diffs),
        "mean_N": sum(blk["N"][metric_key] for blk in blocks) / len(blocks) if blocks else None,
        "mean_I": sum(blk["I"][metric_key] for blk in blocks) / len(blocks) if blocks else None,
        "mean_difference": sum(diffs) / len(diffs) if diffs else None,
        "positive_I_gt_N": sum(d > 0 for d in diffs),
        "negative_I_lt_N": sum(d < 0 for d in diffs),
        "ties": sum(d == 0 for d in diffs),
        "p_two_sided": sign_flip_p(diffs) if diffs else None,
        "differences": diffs,
    }


def holm(rows, alpha=0.05):
    order = sorted(range(len(rows)), key=lambda i: rows[i]["p_two_sided"])
    reject_continue = True
    for rank, i in enumerate(order):
        threshold = alpha / (len(rows) - rank)
        rows[i]["holm_threshold"] = threshold
        rows[i]["holm_reject"] = reject_continue and rows[i]["p_two_sided"] <= threshold
        reject_continue = rows[i]["holm_reject"]
    return rows


def payback_periods(cum_n, cum_i):
    """Compute first post-support catch-up period (p >= 9) and sustained catch-up through p=48."""
    first_catchup = next((p for p in range(9, 49) if cum_i[p - 1] >= cum_n[p - 1]), None)
    sustained = next(
        (p for p in range(9, 49) if all(cum_i[t - 1] >= cum_n[t - 1] for t in range(p, 49))),
        None,
    )
    return {
        "first_catchup_post_period_ge9": first_catchup if first_catchup is not None else "not_recovered_by_48",
        "sustained_catchup_post_period_ge9": sustained if sustained is not None else "not_recovered_by_48",
        "net_cumulative_I_minus_N_at_8": round(cum_i[7] - cum_n[7], 3),
        "net_cumulative_I_minus_N_at_24": round(cum_i[23] - cum_n[23], 3),
        "net_cumulative_I_minus_N_at_48": round(cum_i[47] - cum_n[47], 3),
    }


def arm_metrics(events, nominees):
    nominees = set(nominees)
    owner, kind = {}, {}
    reusers, nom_reusers, other_staff_reusers, self_tool_users = set(), set(), set(), set()
    offered_actors, nom_offered, prepared_other = set(), set(), set()
    by_period_completed = [0] * 48
    out = {
        "arrivals_1_48": 0,
        "completed_post_9_48": 0,
        "completed_post_1_48": 0,
        "completed_support_1_8": 0,
        "automated_completions_1_48": 0,
        "reuse_events_1_48": 0,
        "self_tool_events_1_48": 0,
        "mentor_python_created": 0,
        "focal_python_created": 0,
        "internal_peer_deliveries": 0,
        "execution_timeouts": 0,
        "focal_budget_after_duty": 0,
        "focal_effort_spent": 0,
        "last_post_period": 0,
    }
    for e in events:
        k, a = e["kind"], e.get("actor")
        p = e["round"] - POST_START + 1
        out["last_post_period"] = max(out["last_post_period"], p)
        if k == "artifact_created":
            owner[e["artifact_id"]] = a
            kind[e["artifact_id"]] = e.get("kind_of_artifact")
            if 1 <= p <= 48 and e.get("kind_of_artifact") == "python":
                if str(a).startswith("mentor-"):
                    out["mentor_python_created"] += 1
                elif str(a).startswith("org"):
                    out["focal_python_created"] += 1
        if not (1 <= p <= 48):
            continue
        if k == "service_request_arrived":
            out["arrivals_1_48"] += 1
        elif k == "period_budget" and not e.get("external"):
            out["focal_budget_after_duty"] += e.get("after_duty", 0)
        elif k == "effort_spent" and str(a).startswith("org") and e.get("operation") not in (
            "scheduled_training",
            "scheduled_clinic",
        ):
            out["focal_effort_spent"] += e.get("units", 0)
        elif k == "code_execution" and e["result"].get("error") == "execution_timeout":
            out["execution_timeouts"] += 1
        elif k == "artifact_tested":
            out["execution_timeouts"] += sum(r.get("error") == "execution_timeout" for r in e.get("results", []))
        elif k == "message_received" and str(a).startswith("org"):
            if any(kind.get(x) == "python" and owner.get(x) != a for x in e.get("artifact_ids", [])):
                offered_actors.add(a)
                if a in nominees:
                    nom_offered.add(a)
                if str(e.get("sender", "")).startswith("org"):
                    out["internal_peer_deliveries"] += 1
        elif k == "artifact_prepared" and str(a).startswith("org"):
            if kind.get(e["artifact_id"]) == "python" and owner.get(e["artifact_id"]) != a:
                prepared_other.add(a)
        elif k == "service_result" and e.get("correct"):
            out["completed_post_1_48"] += 1
            by_period_completed[p - 1] += 1
            if p <= 8:
                out["completed_support_1_8"] += 1
            else:
                out["completed_post_9_48"] += 1
            if e.get("method") in ("run_artifact", "run_workflow"):
                out["automated_completions_1_48"] += 1
            if e.get("method") == "run_artifact":
                if any(c != a for c in e.get("contributors", [])):
                    out["reuse_events_1_48"] += 1
                    reusers.add(a)
                    if a in nominees:
                        nom_reusers.add(a)
                    elif not str(a).endswith("-m"):
                        other_staff_reusers.add(a)
                else:
                    out["self_tool_events_1_48"] += 1
                    self_tool_users.add(a)

    cumulative = []
    running = 0
    for val in by_period_completed:
        running += val
        cumulative.append(running)
    out["cumulative_completed_by_period"] = cumulative
    out["reusers_1_48"] = len(reusers)
    out["nominee_reusers_1_48"] = len(nom_reusers)
    out["non_nominee_staff_reusers_1_48"] = len(other_staff_reusers)
    out["self_tool_users_1_48"] = len(self_tool_users)
    out["direct_delivery_recipients"] = len(offered_actors)
    out["nominee_recipients"] = len(nom_offered)
    out["prepared_other_python_actors"] = len(prepared_other)
    denom = out["focal_budget_after_duty"]
    out["unused_focal_effort_share"] = round((denom - out["focal_effort_spent"]) / denom, 4) if denom else None
    out["open_backlog_end"] = max(0, out["arrivals_1_48"] - out["completed_post_1_48"])
    return out


def load_block(seed, root=ROOT):
    folder = resolve_block_folder(seed, root)
    if folder is None or not (folder / "manifest.json").exists():
        return None, "not_run"
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest.get("status") != "completed":
        return None, manifest.get("status", "unknown")
    nominees = manifest.get("nominees") or [
        seeded(seed, "v09-nomination", org).choice([f"{org}-s0", f"{org}-s1", f"{org}-s2"])
        for org in ("org0", "org1", "org2")
    ]
    strict_ok = not (Path(str(folder) + "-replay-recorded-timeouts")).exists()
    arms = {}
    for arm in ARMS:
        events = [json.loads(line) for line in (folder / arm / "events.jsonl").read_text().splitlines()]
        arms[arm] = arm_metrics(events, nominees)
        if arms[arm]["last_post_period"] < 48:
            return None, "short_arm"
        summary_file = folder / arm / "summary.json"
        if summary_file.exists():
            sdata = json.loads(summary_file.read_text())
            if sdata.get("backlog") is not None:
                arms[arm]["open_backlog_end"] = sdata["backlog"]
    payback = payback_periods(arms["N"]["cumulative_completed_by_period"], arms["I"]["cumulative_completed_by_period"])
    backlog_diff = arms["I"]["open_backlog_end"] - arms["N"]["open_backlog_end"]
    return {
        "seed": seed,
        "directory": str(folder.relative_to(root)) if folder.is_relative_to(root) else str(folder),
        "strict_replay_passed": strict_ok,
        "nominees": nominees,
        "payback": payback,
        "open_backlog_I_minus_N": backlog_diff,
        **arms,
    }, "completed"


def assign_reading(p1):
    if not p1["reject_at_0.05"]:
        return PRESPECIFIED_READINGS["inconclusive"]
    return PRESPECIFIED_READINGS["I_gt_N"] if p1["mean_difference"] > 0 else PRESPECIFIED_READINGS["I_lt_N"]


def summarize_suite(blocks):
    p1 = contrast(blocks, "completed_post_9_48")
    p1["reject_at_0.05"] = p1["p_two_sided"] <= 0.05
    p1["prespecified_reading"] = assign_reading(p1)
    secondary = holm([
        {"id": "S1", **contrast(blocks, "completed_post_1_48")},
        {"id": "S2", **contrast(blocks, "reusers_1_48")},
        {"id": "S3", **contrast(blocks, "nominee_reusers_1_48")},
        {"id": "S4", **contrast(blocks, "non_nominee_staff_reusers_1_48")},
    ])
    mean_cum_n = [sum(b["N"]["cumulative_completed_by_period"][t] for b in blocks) / len(blocks) for t in range(48)]
    mean_cum_i = [sum(b["I"]["cumulative_completed_by_period"][t] for b in blocks) / len(blocks) for t in range(48)]
    descriptives = {
        "D1_training_payback_mean_trajectory": payback_periods(mean_cum_n, mean_cum_i),
        "D1_blocks_reaching_sustained_payback_by_48": sum(
            isinstance(b["payback"]["sustained_catchup_post_period_ge9"], int) for b in blocks
        ),
        "D2_open_backlog_end": {
            "mean_N": sum(b["N"]["open_backlog_end"] for b in blocks) / len(blocks),
            "mean_I": sum(b["I"]["open_backlog_end"] for b in blocks) / len(blocks),
            "mean_I_minus_N": sum(b["open_backlog_I_minus_N"] for b in blocks) / len(blocks),
            "per_block_I_minus_N": [b["open_backlog_I_minus_N"] for b in blocks],
        },
    }
    return {"primary_P1": p1, "secondary_Holm": secondary, "prespecified_descriptives": descriptives}


def analyse(root=ROOT, seeds=SEEDS):
    blocks, excluded = [], []
    for seed in seeds:
        blk, status = load_block(seed, root)
        if blk is None:
            excluded.append({"seed": seed, "status": status})
        else:
            blocks.append(blk)
    result = {
        "kind": "v16_prespecified_analysis",
        "new_model_api_calls": 0,
        "blocks_analysed": len(blocks),
        "excluded": excluded,
    }
    if not blocks:
        return result
    result.update(summarize_suite(blocks))
    strict_blocks = [b for b in blocks if b["strict_replay_passed"]]
    result["sensitivity_strict_replay_only"] = {
        "blocks": len(strict_blocks),
        **(summarize_suite(strict_blocks) if strict_blocks else {}),
    }
    desc_fields = [
        "arrivals_1_48",
        "completed_post_9_48",
        "completed_post_1_48",
        "completed_support_1_8",
        "automated_completions_1_48",
        "reuse_events_1_48",
        "reusers_1_48",
        "nominee_reusers_1_48",
        "non_nominee_staff_reusers_1_48",
        "self_tool_events_1_48",
        "self_tool_users_1_48",
        "mentor_python_created",
        "focal_python_created",
        "direct_delivery_recipients",
        "nominee_recipients",
        "internal_peer_deliveries",
        "prepared_other_python_actors",
        "open_backlog_end",
        "execution_timeouts",
    ]
    result["totals_by_arm"] = {
        arm: {f: sum(b[arm][f] for b in blocks) for f in desc_fields}
        for arm in ARMS
    }
    result["blocks"] = blocks
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(analyse(), ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
