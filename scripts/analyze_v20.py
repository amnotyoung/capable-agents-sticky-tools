"""Prespecified v2.0 analysis (L1 = 1.125, alumni with their own workload, N vs I, 20 blocks).

Read-only; makes zero model/API calls. Plan: research/v20_self_built_champion_design_draft_2026-11-26.md,
section 5. Arm I is the bundle the plan calls I_v2. Every test uses the block-paired difference I - N
over post-periods 1-48 with an exact two-sided sign-flip test.

Primary confirmatory test (P1), alpha = 0.05:
  E1_self: internal actors who are not nominees (staff and managers, 0-9 per society) with at least one
  verified run_artifact completion of a tool whose contributors include a nominee.

Secondary confirmatory tests (Holm over four contrasts, two-sided 0.05):
  S1 E1_hub: as E1_self, or the executed tool had earlier reached the actor in a message from a nominee.
  S2: non-nominee operational staff (0-6) with verified cross-author reuse, any author.
  S3: verified cross-author reuse events in which an author's organization differs from the executor's,
      counting the two alumni organizations as well.
  S4: verified completions of focal-organization requests in post-periods 9-48.

Descriptive indicators without tests (section 5.2): tool production and reuse by author class, same- versus
other-organization reach, requested versus unsolicited delivery, execution checks (workshop use, exchange
participation, alumni own-queue load) and the cost side (payback, backlog, champions' own output and effort).

    /opt/homebrew/bin/python3 scripts/analyze_v20.py --output research/v20_results.json
"""

import argparse
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ARMS = ("N", "I")
POST_START = 2
POST_PERIODS = 48
SHARING_OPERATIONS = ("join_exchange", "message", "publish", "share_reference", "share_job", "contribute_demo")

PRESPECIFIED_READINGS = {
    "I_gt_N": (
        "With alumni carrying their own workload (L1 = 1.125), the current-programme bundle of an own-tool "
        "workshop, a hub-leader role and standing exchange events increased the spread of champion-built "
        "tools to colleagues. The bundle is not separated into the effects of its parts. Reported together "
        "with the production induced by the workshop budget restriction, the share of unsolicited champion "
        "deliveries and the champions' own costs."
    ),
    "inconclusive": (
        "Inconclusive at this number of blocks: the additional effect of the current-programme bundle "
        "cannot be judged. This is not evidence of no effect."
    ),
    "I_lt_N": (
        "Suggests that, without protected time for diffusion under overtime-level load, course deductions "
        "and exchange or sharing activity may have displaced ordinary service work or self-initiated tool "
        "building. Not generalized to an adverse effect of hub-leader policy itself."
    ),
}
UPTAKE_NOTE = (
    " Execution checks fell below the prespecified thresholds, so the treatment may not have been taken up."
)


def org_of(actor):
    actor = str(actor)
    if actor.startswith("mentor-"):
        return "external" + actor.split("-")[1]
    return actor.split("-")[0]


def is_internal(actor):
    return str(actor).startswith("org")


def resolve_block_folder(seed, root=ROOT):
    best = root / f"runs/autonomy-v20-seed{seed}"
    k = 1
    while (root / f"runs/autonomy-v20-seed{seed}-resume{k}").exists():
        best = root / f"runs/autonomy-v20-seed{seed}-resume{k}"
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
    return sum(n for s, n in dist.items() if abs(s) >= observed) / 2 ** len(nonzero)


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
    horizon = len(cum_n)
    first = next((p for p in range(9, horizon + 1) if cum_i[p - 1] >= cum_n[p - 1]), None)
    sustained = next(
        (p for p in range(9, horizon + 1) if all(cum_i[t - 1] >= cum_n[t - 1] for t in range(p, horizon + 1))), None)
    missing = f"not_recovered_by_{horizon}"
    return {
        "first_catchup_post_period_ge9": first if first is not None else missing,
        "sustained_catchup_post_period_ge9": sustained if sustained is not None else missing,
        "net_cumulative_I_minus_N_at_8": cum_i[7] - cum_n[7] if horizon >= 8 else None,
        "net_cumulative_I_minus_N_at_end": cum_i[-1] - cum_n[-1],
    }


def arm_metrics(events, nominees, post_periods=POST_PERIODS):
    """All v2.0 measures for one society from its event log."""
    nominees = set(nominees)
    owner, kind = {}, {}
    sent = []  # (round, sender, target) for every message, to date requests against deliveries
    grants = []  # (round, granter, requester) for case access grants
    first_delivery = {}  # (recipient, artifact) -> (received round, nominee sender)
    e1_self, e1_hub, staff_reusers = set(), set(), set()
    reach = {"e1_self_same_org": set(), "e1_self_other_org": set(), "e1_hub_same_org": set(), "e1_hub_other_org": set()}
    delivery_reuse = {}  # (recipient, nominee, artifact) -> requested?
    by_period = [0] * post_periods
    exchange = []
    out = {
        "internal_arrivals": 0, "external_arrivals": 0,
        "completed_internal_1_48": 0, "completed_internal_9_48": 0, "completed_external_1_48": 0,
        "completed_by_champions_1_48": 0,
        "reuse_events": 0, "reuse_events_champion_authored": 0, "reuse_events_mentor_authored": 0,
        "reuse_events_other_internal_authored": 0, "cross_org_reuse_events": 0, "self_tool_events": 0,
        "champion_python_created_1_8": 0, "champion_python_created_9_48": 0,
        "other_internal_python_created": 0, "mentor_python_created": 0,
        "workshop_units_granted": 0, "workshop_units_spent": 0,
        "champion_messages": 0, "champion_messages_with_tools": 0, "champion_sharing_effort": 0,
        "execution_timeouts": 0, "last_post_period": 0,
    }
    for e in events:
        k, a = e["kind"], e.get("actor")
        p = e["round"] - POST_START + 1
        out["last_post_period"] = max(out["last_post_period"], p)
        if k == "artifact_created":
            owner[e["artifact_id"]], kind[e["artifact_id"]] = a, e.get("kind_of_artifact")
        elif k == "message_sent":
            sent.append((e["round"], a, e.get("target")))
        elif k == "case_access_responded" and e.get("decision") == "grant":
            grants.append((e["round"], a, e.get("requester")))
        elif k == "message_received" and e.get("sender") in nominees:
            for x in e.get("artifact_ids", []):
                first_delivery.setdefault((a, x), (e["round"], e["sender"]))
        if not 1 <= p <= post_periods:
            continue
        if k == "service_request_arrived":
            out["internal_arrivals" if is_internal(e.get("org")) else "external_arrivals"] += 1
        elif k == "artifact_created" and e.get("kind_of_artifact") == "python":
            if a in nominees:
                out["champion_python_created_1_8" if p <= 8 else "champion_python_created_9_48"] += 1
            elif is_internal(a):
                out["other_internal_python_created"] += 1
            else:
                out["mentor_python_created"] += 1
        elif k == "workshop_effort_granted":
            out["workshop_units_granted"] += e["units"]
        elif k == "workshop_effort_spent":
            out["workshop_units_spent"] += e["units"]
        elif k == "exchange_held":
            who = e["participants"]
            exchange.append({
                "post_period": e["post_period"], "participants": len(who),
                "champions": sum(x in nominees for x in who),
                "alumni": sum(not is_internal(x) for x in who),
                "others": sum(is_internal(x) and x not in nominees for x in who),
                "tools_listed": e.get("tools_listed", 0)})
        elif k == "message_sent" and a in nominees:
            out["champion_messages"] += 1
            out["champion_messages_with_tools"] += bool(e.get("artifact_ids"))
        elif k == "effort_spent" and a in nominees and e.get("operation") in SHARING_OPERATIONS:
            out["champion_sharing_effort"] += e.get("units", 0)
        elif k == "code_execution" and e["result"].get("error") == "execution_timeout":
            out["execution_timeouts"] += 1
        elif k == "artifact_tested":
            out["execution_timeouts"] += sum(r.get("error") == "execution_timeout" for r in e.get("results", []))
        elif k == "service_result" and e.get("correct"):
            if is_internal(e.get("service_org")):
                out["completed_internal_1_48"] += 1
                by_period[p - 1] += 1
                out["completed_internal_9_48"] += p >= 9
            else:
                out["completed_external_1_48"] += 1
            out["completed_by_champions_1_48"] += a in nominees
            if e.get("method") != "run_artifact":
                continue
            authors = {c for c in e.get("contributors", []) if c != a}
            if not authors:
                out["self_tool_events"] += 1
                continue
            out["reuse_events"] += 1
            champions = authors & nominees
            label = ("champion" if champions else "mentor" if any(not is_internal(c) for c in authors)
                     else "other_internal")
            out[f"reuse_events_{label}_authored"] += 1
            out["cross_org_reuse_events"] += any(org_of(c) != org_of(a) for c in authors)
            if not is_internal(a) or a in nominees:
                continue
            if not str(a).endswith("-m"):
                staff_reusers.add(a)
            deliverers = set()
            for x in e.get("executed_artifacts", []):
                if (a, x) in first_delivery and first_delivery[(a, x)][0] <= e["round"]:
                    received, nominee = first_delivery[(a, x)]
                    deliverers.add(nominee)
                    send_round = received - 1
                    asked = (any(r < send_round and s == a and t == nominee for r, s, t in sent)
                             or any(r < send_round and g == a and q == nominee for r, g, q in grants))
                    delivery_reuse.setdefault((a, nominee, x), asked)
            if champions:
                e1_self.add(a)
                for c in champions:
                    reach["e1_self_same_org" if org_of(c) == org_of(a) else "e1_self_other_org"].add(a)
            if champions or deliverers:
                e1_hub.add(a)
                for c in champions | deliverers:
                    reach["e1_hub_same_org" if org_of(c) == org_of(a) else "e1_hub_other_org"].add(a)
    cumulative, running = [], 0
    for value in by_period:
        running += value
        cumulative.append(running)
    out.update(
        cumulative_internal_completed=cumulative,
        e1_self=len(e1_self), e1_hub=len(e1_hub), non_nominee_staff_reusers=len(staff_reusers),
        **{name: len(members) for name, members in reach.items()},
        champion_deliveries_reused=len(delivery_reuse),
        champion_deliveries_reused_after_request=sum(delivery_reuse.values()),
        champion_deliveries_reused_unsolicited=sum(not v for v in delivery_reuse.values()),
        open_backlog_internal_end=max(0, out["internal_arrivals"] - out["completed_internal_1_48"]),
        open_backlog_external_end=max(0, out["external_arrivals"] - out["completed_external_1_48"]),
        workshop_use_rate=(out["workshop_units_spent"] / out["workshop_units_granted"]
                           if out["workshop_units_granted"] else None),
        exchange_events=exchange,
    )
    return out


def load_block(seed, root=ROOT, post_periods=POST_PERIODS):
    folder = resolve_block_folder(seed, root)
    if folder is None or not (folder / "manifest.json").exists():
        return None, "not_run"
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest.get("status") != "completed":
        return None, manifest.get("status", "unknown")
    nominees = manifest["nominees"]
    arms = {}
    for arm in ARMS:
        events = [json.loads(line) for line in (folder / arm / "events.jsonl").read_text().splitlines()]
        arms[arm] = arm_metrics(events, nominees, post_periods)
        if arms[arm]["last_post_period"] < post_periods:
            return None, "short_arm"
    return {
        "seed": seed,
        "directory": str(folder.relative_to(root)) if folder.is_relative_to(root) else str(folder),
        "strict_replay_passed": not Path(str(folder) + "-replay-recorded-timeouts").exists(),
        "nominees": nominees,
        "payback": payback_periods(arms["N"]["cumulative_internal_completed"], arms["I"]["cumulative_internal_completed"]),
        **arms,
    }, "completed"


def execution_checks(blocks, thresholds):
    """Pooled take-up of the arm I treatment against the thresholds fixed in the frozen protocol."""
    granted = sum(b["I"]["workshop_units_granted"] for b in blocks)
    spent = sum(b["I"]["workshop_units_spent"] for b in blocks)
    held = [x for b in blocks for x in b["I"]["exchange_events"]]
    rates = {
        "workshop_use_rate": spent / granted if granted else None,
        "exchange_participation": {
            "champions": sum(x["champions"] for x in held) / (3 * len(held)) if held else None,
            "alumni": sum(x["alumni"] for x in held) / (2 * len(held)) if held else None,
            "others": sum(x["others"] for x in held) / (9 * len(held)) if held else None,
        },
        "exchange_events_held": len(held),
    }
    below = []
    if thresholds:
        if rates["workshop_use_rate"] is None or rates["workshop_use_rate"] < thresholds["workshop_use_rate_min"]:
            below.append("workshop_use_rate")
        for group, minimum in thresholds["exchange_participation_min"].items():
            value = rates["exchange_participation"][group]
            if value is None or value < minimum:
                below.append("exchange_participation." + group)
    return {**rates, "thresholds": thresholds, "below_threshold": below}


def summarize_suite(blocks, thresholds=None):
    checks = execution_checks(blocks, thresholds)
    p1 = contrast(blocks, "e1_self")
    p1["reject_at_0.05"] = p1["p_two_sided"] <= 0.05
    if not p1["reject_at_0.05"]:
        reading = PRESPECIFIED_READINGS["inconclusive"] + (UPTAKE_NOTE if checks["below_threshold"] else "")
    else:
        reading = PRESPECIFIED_READINGS["I_gt_N" if p1["mean_difference"] > 0 else "I_lt_N"]
    p1["prespecified_reading"] = reading
    secondary = holm([
        {"id": "S1", **contrast(blocks, "e1_hub")},
        {"id": "S2", **contrast(blocks, "non_nominee_staff_reusers")},
        {"id": "S3", **contrast(blocks, "cross_org_reuse_events")},
        {"id": "S4", **contrast(blocks, "completed_internal_9_48")},
    ])
    horizon = len(blocks[0]["N"]["cumulative_internal_completed"])
    mean_n = [sum(b["N"]["cumulative_internal_completed"][t] for b in blocks) / len(blocks) for t in range(horizon)]
    mean_i = [sum(b["I"]["cumulative_internal_completed"][t] for b in blocks) / len(blocks) for t in range(horizon)]
    fields = [
        "champion_python_created_1_8", "champion_python_created_9_48", "other_internal_python_created",
        "mentor_python_created", "reuse_events", "reuse_events_champion_authored", "reuse_events_mentor_authored",
        "reuse_events_other_internal_authored", "self_tool_events", "e1_self_same_org", "e1_self_other_org",
        "e1_hub_same_org", "e1_hub_other_org", "champion_deliveries_reused",
        "champion_deliveries_reused_after_request", "champion_deliveries_reused_unsolicited",
        "champion_messages", "champion_messages_with_tools", "champion_sharing_effort",
        "completed_by_champions_1_48", "completed_internal_1_48", "completed_external_1_48",
        "open_backlog_internal_end", "open_backlog_external_end", "workshop_units_granted",
        "workshop_units_spent", "execution_timeouts",
    ]
    return {
        "primary_P1": p1,
        "secondary_Holm": secondary,
        "execution_checks": checks,
        "descriptives_no_tests": {
            "totals_by_arm": {arm: {f: sum(b[arm][f] for b in blocks) for f in fields} for arm in ARMS},
            "training_payback_mean_trajectory": payback_periods(mean_n, mean_i),
            "blocks_reaching_sustained_payback": sum(
                isinstance(b["payback"]["sustained_catchup_post_period_ge9"], int) for b in blocks),
            "delivery_definition": (
                "A reused champion delivery counts as requested when, before the champion sent it, the recipient "
                "had messaged that champion or granted that champion access to a case; otherwise unsolicited."),
            "author_class_definition": (
                "A reuse event is champion-authored if any author other than the executor is a nominee, else "
                "mentor-authored if any such author is an alumnus, else other-internal."),
        },
    }


def find_protocol(root=ROOT):
    found = sorted((root / "research").glob("v20_frozen_protocol_*.json"))
    if len(found) != 1:
        raise SystemExit("Exactly one frozen v2.0 protocol is required; found %d" % len(found))
    return json.loads(found[0].read_text())


def analyse(root=ROOT, seeds=None, thresholds=None, post_periods=POST_PERIODS):
    if seeds is None:
        protocol = find_protocol(root)
        seeds = protocol["inputs"]["matrix_seeds"]
        thresholds = {k: protocol["inputs"]["manipulation_thresholds"][k]
                      for k in ("workshop_use_rate_min", "exchange_participation_min")}
    blocks, excluded = [], []
    for seed in seeds:
        blk, status = load_block(seed, root, post_periods)
        if blk is None:
            excluded.append({"seed": seed, "status": status})
        else:
            blocks.append(blk)
    result = {
        "kind": "v20_prespecified_analysis",
        "new_model_api_calls": 0,
        "arm_note": "Arm I is the bundle the plan calls I_v2.",
        "blocks_analysed": len(blocks),
        "excluded": excluded,
        "inclusion": "Blocks whose two arms both completed all post-periods. Others are listed, never imputed or replaced.",
    }
    if not blocks:
        return result
    result.update(summarize_suite(blocks, thresholds))
    strict = [b for b in blocks if b["strict_replay_passed"]]
    result["sensitivity_strict_replay_only"] = {"blocks": len(strict), **(summarize_suite(strict, thresholds) if strict else {})}
    result["blocks"] = blocks
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(analyse(), ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
