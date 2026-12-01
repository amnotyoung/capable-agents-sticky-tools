"""POST HOC, NOT PRESPECIFIED: descriptive trace & rationale audit of v2.0 champion tools and direct deliveries.

Read-only over frozen/preserved v2.0 event logs; makes zero model/API calls, runs no
hypothesis test, and modifies no frozen file. Classifies:
  1. All champion-built Python tools (N=20, I=22) by validation outcome, sharing channel,
     and logged post-creation rationales / subsequent messaging behavior.
  2. All non-building champions (N=45, I=39) by workshop-period activity and reuse of others' tools.
  3. All direct Python-tool delivery pairs (all author classes; n=60 total, 35 reused vs 25 not reused)
     by arrival period (horizon censoring), downstream preparation/testing, and logged rationales.

Usage:
    /opt/homebrew/bin/python3 scripts/posthoc_v20_trace_audit.py \
        --output research/v20_posthoc_trace_audit_2026-12-01.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import analyze_v20 as A  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def actor_class(actor: str, nominees: set[str]) -> str:
    if actor in nominees:
        return "champion"
    return "other_internal" if A.is_internal(actor) else "alumnus"


def audit_v20() -> dict:
    v20 = json.loads((ROOT / "research/v20_results.json").read_text(encoding="utf-8"))
    log_hashes = []
    champion_tools = []
    nonbuilder_records = []
    direct_delivery_pairs = []

    for blk in v20["blocks"]:
        seed = blk["seed"]
        noms = set(blk["nominees"])
        folder = ROOT / blk["directory"]
        shared_path = folder / "shared/events.jsonl"
        shared = [json.loads(l) for l in shared_path.read_text(encoding="utf-8").splitlines()]

        for arm in A.ARMS:
            arm_path = folder / arm / "events.jsonl"
            log_hashes.append({
                "seed": seed,
                "arm": arm,
                "path": str(arm_path.relative_to(ROOT)),
                "sha256": sha256_file(arm_path),
            })
            evs = shared + [json.loads(l) for l in arm_path.read_text(encoding="utf-8").splitlines()]

            owner: dict[str, str] = {}
            born: dict[str, int] = {}
            base_of: dict[str, str | None] = {}
            own_test_pass: set[str] = set()
            own_test_fail: set[str] = set()
            worked_author: set[str] = set()
            pubs: dict[str, list[tuple[int, str]]] = defaultdict(list)
            exchs: dict[str, list[int]] = defaultdict(list)
            msg_sent_tool: dict[str, list[tuple[int, str]]] = defaultdict(list)
            clinic_demo: dict[str, list[int]] = defaultdict(list)
            reached: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
            reused_other: dict[str, set[str]] = defaultdict(set)

            champ_msgs_sent: dict[str, list[tuple[int, str, list[str], str]]] = defaultdict(list)
            champ_msgs_recv: dict[str, list[tuple[int, str, str, str]]] = defaultdict(list)
            plans: dict[str, list[tuple[int, list[str], str, str]]] = defaultdict(list)

            direct_pairs: dict[tuple[str, str], dict] = {}
            prepared_pairs: set[tuple[str, str]] = set()
            tested_pairs: dict[tuple[str, str], list[tuple[int, bool]]] = defaultdict(list)
            reused_pairs: set[tuple[str, str]] = set()
            champ_used_other: dict[str, set[str]] = defaultdict(set)

            for e in evs:
                k, a = e["kind"], e.get("actor")
                p = e["round"] - A.POST_START + 1

                if k == "artifact_created" and e.get("kind_of_artifact") == "python":
                    aid = e["artifact_id"]
                    owner[aid] = a
                    born[aid] = p
                    base_of[aid] = e.get("base_artifact")
                elif k == "artifact_revised" and e.get("artifact_id") in owner:
                    base_of[e["artifact_id"]] = e.get("base_artifact")
                elif k == "artifact_tested" and e.get("artifact_id") in owner:
                    aid = e["artifact_id"]
                    ok = bool(e.get("results")) and all(r.get("passed") for r in e["results"])
                    if a == owner[aid]:
                        (own_test_pass if ok else own_test_fail).add(aid)
                    else:
                        tested_pairs[(aid, a)].append((p, ok))
                elif k == "artifact_published" and e.get("artifact_id") in owner and e.get("scope") != "private":
                    pubs[e["artifact_id"]].append((p, e.get("scope", "")))
                elif k == "exchange_joined":
                    for aid in e.get("artifact_ids", []):
                        if aid in owner:
                            exchs[aid].append(p)
                elif k == "clinic_contribution":
                    for aid in e.get("artifact_ids", []):
                        if aid in owner:
                            clinic_demo[aid].append(p)
                elif k == "message_sent":
                    if a in noms:
                        champ_msgs_sent[a].append((p, e.get("target", ""), e.get("artifact_ids", []), e.get("text", "")))
                    for aid in e.get("artifact_ids", []):
                        if aid in owner and a == owner[aid]:
                            msg_sent_tool[aid].append((p, e.get("target", "")))
                elif k == "message_received":
                    if a in noms:
                        champ_msgs_recv[a].append((p, e.get("sender", ""), e.get("message_kind", ""), e.get("text", "")))
                    for aid in e.get("artifact_ids", []):
                        if aid in owner and a != owner[aid]:
                            reached[aid].append((p, a, e.get("message_kind", "")))
                            direct_pairs.setdefault((aid, a), {
                                "seed": seed,
                                "arm": arm,
                                "artifact_id": aid,
                                "owner": owner[aid],
                                "owner_class": actor_class(owner[aid], noms),
                                "sender": e.get("sender", ""),
                                "recipient": a,
                                "recipient_class": actor_class(a, noms),
                                "first_received_period": p,
                                "message_kind": e.get("message_kind", ""),
                            })
                elif k == "artifact_requested" and e.get("artifact_id") in owner and a != owner[e["artifact_id"]]:
                    reached[e["artifact_id"]].append((p, a, "catalogue_request"))
                elif k == "artifact_prepared" and e.get("artifact_id") in owner and a != owner[e["artifact_id"]]:
                    prepared_pairs.add((e["artifact_id"], a))
                elif k == "service_result" and e.get("correct") and e.get("method") == "run_artifact":
                    for aid in e.get("executed_artifacts", []):
                        if aid not in owner:
                            continue
                        if owner[aid] == a:
                            worked_author.add(aid)
                        else:
                            reused_other[aid].add(a)
                            reused_pairs.add((aid, a))
                            if a in noms:
                                champ_used_other[a].add(actor_class(owner[aid], noms))
                elif k == "plan" and p >= 1:
                    prop = e.get("proposal", {})
                    ops = [x.get("operation", "") for x in prop.get("plan", [])]
                    plans[a].append((p, ops, prop.get("brief_reason", ""), prop.get("memory_note") or ""))

            # 1. Classify every champion-built Python tool
            champ_builders = set()
            for aid, a in owner.items():
                if a not in noms:
                    continue
                champ_builders.add(a)
                has_msg = len(msg_sent_tool[aid]) > 0
                has_pub = len(pubs[aid]) > 0
                has_exch = len(exchs[aid]) > 0
                has_clinic = len(clinic_demo[aid]) > 0
                passed = aid in own_test_pass
                worked = aid in worked_author

                if has_msg:
                    category = "direct_message_sent"
                elif not passed:
                    category = "failed_or_unvalidated_draft"
                elif has_pub or has_exch:
                    category = "passive_offer_only"
                else:
                    category = "kept_strictly_private"

                # Post-creation peer messages sent by author WITHOUT attaching this tool
                other_msgs_after = [
                    m for m in champ_msgs_sent[a]
                    if m[0] >= born[aid] and aid not in m[2]
                ]
                # Peer messages received by author after creation explicitly citing this tool's artifact_id
                peer_msgs_citing_id = [
                    m for m in champ_msgs_recv[a]
                    if m[0] >= born[aid] and m[2] == "message" and aid in m[3]
                ]
                # First publish or exchange brief_reason
                offer_rationales = [
                    {"period": pl[0], "ops": pl[1], "brief_reason": pl[2]}
                    for pl in plans[a]
                    if pl[0] >= born[aid] and any(op in ("publish", "join_exchange", "contribute_demo", "message") for op in pl[1])
                ]
                champion_tools.append({
                    "seed": seed,
                    "arm": arm,
                    "actor": a,
                    "artifact_id": aid,
                    "born_period": born[aid],
                    "own_test_passed": passed,
                    "own_test_failed_any": aid in own_test_fail,
                    "worked_for_author": worked,
                    "published_count": len(pubs[aid]),
                    "exchange_listed_count": len(exchs[aid]),
                    "direct_message_count": len(msg_sent_tool[aid]),
                    "clinic_demo_count": len(clinic_demo[aid]),
                    "reached_actors": sorted({x[1] for x in reached[aid]}),
                    "reused_by_actors": sorted(reused_other[aid]),
                    "category": category,
                    "other_messages_sent_after_creation_without_tool": len(other_msgs_after),
                    "peer_messages_citing_artifact_id": len(peer_msgs_citing_id),
                    "sample_offer_rationales": offer_rationales[:4],
                })

            # 2. Classify non-building champions
            for ch in sorted(noms):
                if ch not in champ_builders:
                    ws_ops = Counter(
                        op for pl in plans[ch]
                        if pl[0] in (1, 3, 5, 7, 8)
                        for op in pl[1]
                    )
                    nonbuilder_records.append({
                        "seed": seed,
                        "arm": arm,
                        "actor": ch,
                        "inspected_in_workshop_periods": ws_ops["inspect"] > 0,
                        "reused_other_tool": len(champ_used_other[ch]) > 0,
                        "reused_other_tool_author_classes": sorted(champ_used_other[ch]),
                    })

            # 3. Classify all direct Python tool delivery pairs
            for key, dp in direct_pairs.items():
                aid, recip = key
                is_reused = key in reused_pairs
                is_prep = key in prepared_pairs
                t_list = tested_pairs[key]
                passed_any_test = any(ok for _, ok in t_list)
                arr_p = dp["first_received_period"]

                # Check post-receipt rationales for explicit rejection/hostility keywords
                post_plans = [pl for pl in plans[recip] if pl[0] >= arr_p]
                rejection_hits = [
                    {"period": pl[0], "ops": pl[1], "brief_reason": pl[2]}
                    for pl in post_plans
                    if any(w in (pl[2] + " " + pl[3]).lower() for w in (
                        "distrust", "don't trust", "do not trust", "prefer my own",
                        "not invented", "decline to use", "refuse to use", "reject the shared",
                        "reject colleague", "won't use colleague", "will not use colleague",
                    ))
                ]

                if is_reused:
                    nonreuse_cat = None
                elif is_prep and passed_any_test:
                    nonreuse_cat = "prepared_and_tested_no_live_run"
                elif is_prep:
                    nonreuse_cat = "prepared_only_late_or_no_test"
                elif arr_p >= 39:
                    nonreuse_cat = "not_prepared_late_arrival_p39_48"
                else:
                    nonreuse_cat = "not_prepared_earlier_competing_work"

                dp_out = {
                    **dp,
                    "reused": is_reused,
                    "prepared": is_prep,
                    "tested_count": len(t_list),
                    "passed_any_synthetic_test": passed_any_test,
                    "late_arrival_p39_48": arr_p >= 39,
                    "nonreuse_category": nonreuse_cat,
                    "explicit_rejection_hits": rejection_hits,
                }
                direct_delivery_pairs.append(dp_out)

    # Aggregate summaries
    tool_summary = {}
    for arm in A.ARMS:
        sub = [t for t in champion_tools if t["arm"] == arm]
        cats = Counter(t["category"] for t in sub)
        passive = [t for t in sub if t["category"] == "passive_offer_only"]
        private = [t for t in sub if t["category"] == "kept_strictly_private"]
        failed = [t for t in sub if t["category"] == "failed_or_unvalidated_draft"]
        sent = [t for t in sub if t["category"] == "direct_message_sent"]
        tool_summary[arm] = {
            "total_champion_tools": len(sub),
            "by_category": dict(cats),
            "working_tools_total": sum(t["worked_for_author"] for t in sub),
            "passive_only_working": sum(t["worked_for_author"] for t in passive),
            "passive_only_reached_via_catalogue": sum(len(t["reached_actors"]) > 0 for t in passive),
            "passive_only_sent_other_msgs_without_tool": sum(t["other_messages_sent_after_creation_without_tool"] > 0 for t in passive),
            "passive_only_received_id_request": sum(t["peer_messages_citing_artifact_id"] > 0 for t in passive),
            "private_only_working": sum(t["worked_for_author"] for t in private),
            "private_only_sent_other_msgs_without_tool": sum(t["other_messages_sent_after_creation_without_tool"] > 0 for t in private),
            "failed_ever_offered": sum((t["published_count"] + t["exchange_listed_count"] + t["direct_message_count"]) > 0 for t in failed),
            "direct_sent_reached_any": sum(len(t["reached_actors"]) > 0 for t in sent),
            "direct_sent_reused_any": sum(len(t["reused_by_actors"]) > 0 for t in sent),
        }

    nonbuilder_summary = {}
    for arm in A.ARMS:
        sub = [r for r in nonbuilder_records if r["arm"] == arm]
        nonbuilder_summary[arm] = {
            "total_nonbuilders": len(sub),
            "inspected_in_workshop_periods": sum(r["inspected_in_workshop_periods"] for r in sub),
            "reused_other_tool": sum(r["reused_other_tool"] for r in sub),
            "reused_alumnus_tool": sum("alumnus" in r["reused_other_tool_author_classes"] for r in sub),
            "reused_internal_tool_only": sum(
                r["reused_other_tool"] and "alumnus" not in r["reused_other_tool_author_classes"] for r in sub
            ),
        }

    reused_all = [d for d in direct_delivery_pairs if d["reused"]]
    nonreused_all = [d for d in direct_delivery_pairs if not d["reused"]]
    direct_summary = {
        "total_direct_pairs": len(direct_delivery_pairs),
        "reused_pairs": len(reused_all),
        "nonreused_pairs": len(nonreused_all),
        "reused_median_arrival_period": median([d["first_received_period"] for d in reused_all]),
        "nonreused_median_arrival_period": median([d["first_received_period"] for d in nonreused_all]),
        "reused_late_p39_48": sum(d["late_arrival_p39_48"] for d in reused_all),
        "nonreused_late_p39_48": sum(d["late_arrival_p39_48"] for d in nonreused_all),
        "nonreused_prepared": sum(d["prepared"] for d in nonreused_all),
        "nonreused_passed_synthetic_test": sum(d["passed_any_synthetic_test"] for d in nonreused_all),
        "nonreused_explicit_rejection_count": sum(len(d["explicit_rejection_hits"]) > 0 for d in nonreused_all),
        "nonreused_by_category": dict(Counter(d["nonreuse_category"] for d in nonreused_all)),
        "nonreused_by_arm_and_category": {
            arm: dict(Counter(d["nonreuse_category"] for d in nonreused_all if d["arm"] == arm))
            for arm in A.ARMS
        },
        "nonreused_by_arm_and_owner_class": {
            arm: dict(Counter(d["owner_class"] for d in nonreused_all if d["arm"] == arm))
            for arm in A.ARMS
        },
    }

    return {
        "kind": "post_hoc_not_prespecified",
        "as_of": "2026-12-01",
        "note": (
            "Descriptive post-hoc audit of logged agent rationales (plan.proposal.brief_reason, "
            "memory_note) and post-creation/post-receipt action trajectories across all 19 completed "
            "v2.0 blocks (38 societies). Zero API calls, no hypothesis tests, no causal claims; "
            "logged rationales represent LLM decision text rather than verified human motives."
        ),
        "champion_tools_summary": tool_summary,
        "nonbuilder_champions_summary": nonbuilder_summary,
        "direct_delivery_pairs_summary": direct_summary,
        "champion_tools": champion_tools,
        "nonbuilder_champions": nonbuilder_records,
        "direct_delivery_pairs": direct_delivery_pairs,
        "log_hashes": log_hashes,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = audit_v20()
    Path(args.output).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("=== CHAMPION TOOLS SUMMARY ===")
    print(json.dumps(out["champion_tools_summary"], indent=2))
    print("\n=== NONBUILDER CHAMPIONS SUMMARY ===")
    print(json.dumps(out["nonbuilder_champions_summary"], indent=2))
    print("\n=== DIRECT DELIVERY PAIRS SUMMARY ===")
    print(json.dumps(out["direct_delivery_pairs_summary"], indent=2))


if __name__ == "__main__":
    main()
