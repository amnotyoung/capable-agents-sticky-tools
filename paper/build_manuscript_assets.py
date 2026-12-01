"""Build reproducible figures and audited summary metrics for paper/manuscript.tex.

Read-only over preserved repository records; makes zero model/API calls and
never modifies frozen runtime, config, or run files.

Usage:
    /opt/homebrew/bin/python3 paper/build_manuscript_assets.py
"""

from __future__ import annotations

import hashlib
import json
import os
os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplcache")
import sys
import zipfile
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from ai_champ_mas.tasks import seeded  # noqa: E402
import analyze_v16  # noqa: E402

PAPER_DIR = ROOT / "paper"
FIG_DIR = PAPER_DIR / "figures"


def is_evicted(path: Path) -> bool:
    return bool(os.stat(path).st_flags & 0x40000000)


def load_json(rel_path: str) -> dict:
    path = ROOT / rel_path
    if not path.exists() or is_evicted(path):
        raise RuntimeError(f"Required local file unavailable or iCloud-evicted: {rel_path}")
    return json.loads(path.read_text(encoding="utf-8"))


def inverted_sign_flip_interval(diffs: list[float], alpha: float = 0.05, step: float = 0.01) -> list[float]:
    """Post-hoc (not prespecified) interval from inverting the exact two-sided sign-flip test.

    Assumes a constant additive shift; returns the smallest and largest shift on a grid whose
    two-sided p-value exceeds alpha. Up to 12 blocks the whole grid is scanned. Above that
    (2**n sign patterns per shift) a coarse grid locates the two ends and only their
    neighbourhoods are scanned at the fine step; the p-value at every scanned shift is exact.
    """
    import itertools

    d = np.asarray(diffs, dtype=float)
    signs = np.array(list(itertools.product([1.0, -1.0], repeat=len(d))))

    def accepted(shift: float) -> bool:
        x = d - shift
        null = np.abs(signs @ np.abs(x))
        return bool((null >= abs(x.sum()) - 1e-9).mean() > alpha)

    lo, hi = d.min() - 40, d.max() + 40
    if len(d) <= 12:
        kept = [shift for shift in np.arange(lo, hi, step) if accepted(shift)]
        return [round(float(min(kept)), 2), round(float(max(kept)), 2)]
    coarse = 0.25
    rough = [shift for shift in np.arange(lo, hi, coarse) if accepted(shift)]
    low_end = [s for s in np.arange(min(rough) - coarse, min(rough) + step, step) if accepted(s)]
    high_end = [s for s in np.arange(max(rough), max(rough) + coarse + step, step) if accepted(s)]
    return [round(float(min(low_end)), 2), round(float(max(high_end)), 2)]


def compute_metrics() -> dict:
    cross = load_json("research/cross_version_reanalysis_2026-11-11.json")
    funnel = load_json("research/v12_reuse_funnel_2026-11-11.json")
    replay_val = load_json("research/v12_recorded_tool_replay_validation_2026-11-11.json")
    v09 = load_json("research/live_autonomy_v09_2026-10-12.json")
    v10 = load_json("research/live_autonomy_v10_2026-10-13.json")
    v11 = load_json("research/live_autonomy_v11_2026-10-13.json")
    s13 = load_json("research/v13_smoke_check_2026-11-11.json")
    s14 = load_json("research/v14_smoke_check_2026-11-12.json")
    s15 = load_json("research/v15_smoke_check_2026-11-12.json")
    v16 = load_json("research/v16_results.json")
    v16_e1 = load_json("research/v16_e1_baseline_2026-11-26.json")
    v20_probe = load_json("research/v20_flex_probe_2026-11-26.json")
    v20_run = load_json("research/v20_run_record_2026-11-28.json")
    v20_rec = load_json("research/v20_analysis_record_2026-11-28.json")
    v20 = load_json("research/v20_results.json")
    v20_funnel = load_json("research/v20_posthoc_funnel_2026-11-28.json")
    v20_trace = load_json("research/v20_posthoc_trace_audit_2026-12-01.json")
    diff_traj = load_json("research/diffusion_trajectories_2026-12-01.json")

    # 1. Cross-version summaries (v0.5 - v0.12 at 24p)
    by_ver: dict[str, dict] = {}
    for row in cross["v05_to_v11"]:
        v = row["version"]
        g = by_ver.setdefault(v, {"societies": 0, "comp_ratio": [], "auto_share": [], "unused": [], "reuse": 0, "N_comp": [], "I_comp": []})
        g["societies"] += 1
        g["comp_ratio"].append(row["completed_per_arrival"])
        g["auto_share"].append(row["automated_share"])
        if row["focal_unused_effort_fraction"] is not None:
            g["unused"].append(row["focal_unused_effort_fraction"])
        g["reuse"] += row["verified_reuse_events"]
        g[f"{row['arm']}_comp"].append(row["completed"])

    v12_24 = cross["v12_at_24_periods"]
    by_ver["v0.12 (24p)"] = {
        "societies": len(v12_24),
        "comp_ratio": [r["completed_per_144_arrivals"] for r in v12_24],
        "auto_share": [r["automated_successes"] / r["completed"] for r in v12_24],
        "unused": [r["focal_unused_effort_fraction"] for r in v12_24],
        "reuse": sum(r["verified_reuse_events"] for r in v12_24),
        "N_comp": [r["completed"] for r in v12_24 if r["arm"] == "N"],
        "I_comp": [r["completed"] for r in v12_24 if r["arm"] == "I"],
    }

    version_summary = {}
    for v, g in by_ver.items():
        version_summary[v] = {
            "societies": g["societies"],
            "comp_ratio_min": round(min(g["comp_ratio"]), 4),
            "comp_ratio_max": round(max(g["comp_ratio"]), 4),
            "comp_ratio_mean": round(sum(g["comp_ratio"]) / len(g["comp_ratio"]), 4),
            "auto_share_min": round(min(g["auto_share"]), 4),
            "auto_share_max": round(max(g["auto_share"]), 4),
            "auto_share_mean": round(sum(g["auto_share"]) / len(g["auto_share"]), 4),
            "unused_min": round(min(g["unused"]), 4) if g["unused"] else None,
            "unused_max": round(max(g["unused"]), 4) if g["unused"] else None,
            "unused_mean": round(sum(g["unused"]) / len(g["unused"]), 4) if g["unused"] else None,
            "reuse_events": g["reuse"],
            "mean_I_minus_N_completed": round(
                (sum(g["I_comp"]) - sum(g["N_comp"])) / len(g["N_comp"]), 2
            ),
        }

    # 2. Isolated capability probes across v0.9 - v0.11
    probe_summary = {}
    total_passed, total_probes, init_passed, init_probes = 0, 0, 0, 0
    for ver, doc in [("v0.9", v09), ("v0.10", v10), ("v0.11", v11)]:
        probe_summary[ver] = {}
        for stage, pdata in doc["probes"].items():
            domains = pdata["summary"]["by_domain"]
            p_sum = sum(x["passed_all"] for x in domains.values())
            n_sum = sum(x["n"] for x in domains.values())
            probe_summary[ver][stage] = {"passed": p_sum, "total": n_sum, "by_domain": domains}
            total_passed += p_sum
            total_probes += n_sum
            if stage == "initial":
                init_passed += p_sum
                init_probes += n_sum

    # 3. Nominee vs non-nominee & manager breakdown across all 42 v0.12 societies
    role_funnel = {
        arm: {
            "nominee_slots": 0, "nominee_offered": 0, "nominee_prepared": 0, "nominee_reused": 0,
            "other_staff_slots": 0, "other_staff_offered": 0, "other_staff_prepared": 0, "other_staff_reused": 0,
            "manager_slots": 0, "manager_offered": 0, "manager_prepared": 0, "manager_reused": 0,
        }
        for arm in ("N", "I")
    }
    by_pair = {}
    for s in funnel["societies"]:
        arm = s["arm"]
        rf = role_funnel[arm]
        noms = {
            seeded(s["seed"], "v09-nomination", org).choice([f"{org}-s0", f"{org}-s1", f"{org}-s2"])
            for org in ("org0", "org1", "org2")
        }
        rf["nominee_slots"] += 3
        rf["other_staff_slots"] += 6
        rf["manager_slots"] += 3
        for a in s["offered"]:
            if a.endswith("-m"):
                rf["manager_offered"] += 1
                rf["manager_prepared"] += int(a in s["prepared"])
                rf["manager_reused"] += int(a in s["reusers"])
            elif a in noms:
                rf["nominee_offered"] += 1
                rf["nominee_prepared"] += int(a in s["prepared"])
                rf["nominee_reused"] += int(a in s["reusers"])
            else:
                rf["other_staff_offered"] += 1
                rf["other_staff_prepared"] += int(a in s["prepared"])
                rf["other_staff_reused"] += int(a in s["reusers"])
        by_pair.setdefault((s["variant"], s["seed"]), {})[arm] = (s, noms)

    nom_offer_diffs, nom_reuse_diffs = [], []
    for (_, _), arms in sorted(by_pair.items()):
        if "N" in arms and "I" in arms:
            sN, noms = arms["N"]
            sI, _ = arms["I"]
            nom_offer_diffs.append(sum(a in noms for a in sI["offered"]) - sum(a in noms for a in sN["offered"]))
            nom_reuse_diffs.append(sum(a in noms for a in sI["reusers"]) - sum(a in noms for a in sN["reusers"]))

    # 4. Event-level contextual audit on hash-faithful v0.12 logs (frozen in research/ for standalone reproducibility)
    v12_audit_path = ROOT / "research/v12_context_audit_2026-11-30.json"
    if v12_audit_path.exists() and not is_evicted(v12_audit_path):
        v12_audit_doc = load_json("research/v12_context_audit_2026-11-30.json")
        v12_audit_summary = v12_audit_doc["summary"]
    else:
        mismatch_pairs = {("A", 4102), ("B", 4103), ("C", 4102), ("E", 4102)}
        avail_logs = {}
        included_societies, excluded_societies = [], []
        for s in funnel["societies"]:
            v, seed, arm = s["variant"], s["seed"], s["arm"]
            opts = [
                ROOT / f"runs/autonomy-v12-{v}-seed{seed}-resume1/{arm}/events.jsonl",
                ROOT / f"runs/autonomy-v12-{v}-seed{seed}/{arm}/events.jsonl",
                ROOT / f"runs/autonomy-v12-{v}-seed{seed}-replay-recorded-tools/{arm}/events.jsonl",
            ]
            if (v, seed) not in mismatch_pairs:
                opts.append(ROOT / f"runs/autonomy-v12-{v}-seed{seed}-replay/{arm}/events.jsonl")
            chosen = None
            for p in opts:
                if p.exists() and not is_evicted(p):
                    avail_logs[(v, seed, arm)] = p
                    chosen = p
                    break
            if chosen is not None:
                raw_bytes = chosen.read_bytes()
                included_societies.append({
                    "variant": v,
                    "seed": seed,
                    "arm": arm,
                    "path": str(chosen.relative_to(ROOT)),
                    "events_sha256": hashlib.sha256(raw_bytes).hexdigest(),
                    "funnel_offered_recipients": len(s["offered"]),
                    "funnel_reusers": len(s["reusers"]),
                })
            else:
                reason = (
                    "raw events.jsonl offloaded by cloud storage (iCloud Drive) and unloaded replay diverged on wall-clock timeout"
                    if (v, seed) in mismatch_pairs
                    else "interrupted (<48-period) run without replay directory and raw events.jsonl offloaded by cloud storage (iCloud Drive)"
                )
                excluded_societies.append({
                    "variant": v,
                    "seed": seed,
                    "arm": arm,
                    "in_replay_timeout_pair": (v, seed) in mismatch_pairs,
                    "reason": reason,
                    "funnel_offered_recipients": len(s["offered"]),
                    "funnel_reusers": len(s["reusers"]),
                })

        recipient_context = {}
        total_delivery_msgs = 0
        for (v, seed, arm), path in sorted(avail_logs.items()):
            evs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            arts, reused = {}, set()
            for e in evs:
                if e["kind"] == "artifact_created":
                    arts[e["artifact_id"]] = (e["actor"], e["kind_of_artifact"])
                elif (
                    e["kind"] == "service_result"
                    and e.get("method") == "run_artifact"
                    and e.get("correct")
                    and any(c != e["actor"] for c in e.get("contributors", []))
                ):
                    reused.add(e["actor"])
            cur_tests, cur_grants = {}, set()
            for e in evs:
                k = e["kind"]
                if k == "test_scope_recorded":
                    cur_tests.setdefault(e["artifact_id"], []).append(e["scope"].get("organization"))
                elif k == "case_access_responded" and e.get("decision") == "grant":
                    cur_grants.add((e["actor"], e["requester"]))
                elif k == "message_received" and str(e.get("actor", "")).startswith("org"):
                    py_ids = [
                        x for x in e.get("artifact_ids", [])
                        if arts.get(x, (None, None))[1] == "python" and arts.get(x, (None, None))[0] != e["actor"]
                    ]
                    if py_ids:
                        total_delivery_msgs += 1
                        key = (v, seed, arm, e["actor"])
                        if key not in recipient_context:
                            aid, sender = e["actor"], e["sender"]
                            org = aid.split("-")[0]
                            t_orgs = [t for x in py_ids for t in cur_tests.get(x, [])]
                            recipient_context[key] = {
                                "variant": v,
                                "seed": seed,
                                "arm": arm,
                                "recipient": aid,
                                "sender": sender,
                                "is_manager": aid.endswith("-m"),
                                "prior_grant": (aid, sender) in cur_grants,
                                "tested_on_own_org": org in t_orgs,
                                "tested_only_external": bool(t_orgs) and all(str(t).startswith("external") for t in t_orgs),
                                "reused": aid in reused,
                            }

        rc_vals = list(recipient_context.values())
        n_staff_rc = [x for x in rc_vals if x["arm"] == "N" and not x["is_manager"]]
        v12_audit_summary = {
            "hash_faithful_societies_inspected": len(avail_logs),
            "total_societies": 42,
            "delivery_messages": total_delivery_msgs,
            "unique_recipients": len(rc_vals),
            "tested_on_recipient_org": sum(x["tested_on_own_org"] for x in rc_vals),
            "tested_only_external": sum(x["tested_only_external"] for x in rc_vals),
            "arm_N_staff_recipients": len(n_staff_rc),
            "arm_N_staff_with_prior_grant": sum(x["prior_grant"] for x in n_staff_rc),
        }
        v12_audit_doc = {
            "as_of": "2026-11-30",
            "description": (
                "Frozen output of the post-hoc event-level contextual delivery audit across the 30 of 42 v0.12 "
                "societies whose hash-faithful events.jsonl logs were locally resident on disk at audit time "
                "(12 societies had raw events.jsonl offloaded by macOS iCloud Drive: 2 in replay-timeout pairs "
                "and 10 interrupted runs without a separate replay directory)."
            ),
            "summary": v12_audit_summary,
            "included_societies": included_societies,
            "excluded_societies": excluded_societies,
            "recipients": rc_vals,
        }
        v12_audit_path.write_text(json.dumps(v12_audit_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 5. Study 2 (v0.16) pathway audit and 8-block common-prefix (p <= 41) sensitivity
    v16_supp_path = ROOT / "research/v16_pathway_and_sensitivity_2026-11-26.json"
    v16_reg_path = ROOT / "runs/v16_resume_registry.json"
    if v16_reg_path.exists() and not is_evicted(v16_reg_path):
        v16_reg = load_json("runs/v16_resume_registry.json")
        v16_pathways = {
            arm: {
                "reusers_via_mentor_msg": 0,
                "reusers_via_internal_msg_only": 0,
                "reusers_via_repo_only": 0,
                "manager_reusers": 0,
                "reuse_events_mentor_authored": 0,
                "reuse_events_nominee_authored": 0,
                "reuse_events_other_internal_authored": 0,
                "workflow_completions": 0,
            }
            for arm in ("N", "I")
        }
        v16_cum_diff_trajectories = []
        for blk in v16["blocks"]:
            noms = set(blk["nominees"])
            folder = ROOT / blk["directory"]
            cN = blk["N"]["cumulative_completed_by_period"]
            cI = blk["I"]["cumulative_completed_by_period"]
            v16_cum_diff_trajectories.append({
                "seed": blk["seed"],
                "diff_by_period": [i_val - n_val for n_val, i_val in zip(cN, cI)],
            })
            for arm in ("N", "I"):
                evs = [json.loads(line) for line in (folder / arm / "events.jsonl").read_text(encoding="utf-8").splitlines()]
                owner, kind = {}, {}
                mentor_deliv, peer_deliv, reusers = set(), set(), set()
                pw = v16_pathways[arm]
                for e in evs:
                    k, a = e["kind"], e.get("actor")
                    p = e["round"] - 2 + 1
                    if k == "artifact_created":
                        owner[e["artifact_id"]] = a
                        kind[e["artifact_id"]] = e.get("kind_of_artifact")
                    if not (1 <= p <= 48):
                        continue
                    if k == "message_received" and str(a).startswith("org"):
                        pys = [x for x in e.get("artifact_ids", []) if kind.get(x) == "python" and owner.get(x) != a]
                        if pys:
                            s = str(e.get("sender", ""))
                            if s.startswith("mentor"):
                                mentor_deliv.add(a)
                            elif s.startswith("org"):
                                peer_deliv.add(a)
                    elif k == "service_result" and e.get("correct"):
                        if e.get("method") == "run_workflow":
                            pw["workflow_completions"] += 1
                        elif e.get("method") == "run_artifact":
                            others = [c for c in e.get("contributors", []) if c != a]
                            if others:
                                reusers.add(a)
                                c0 = str(others[0])
                                if c0.startswith("mentor"):
                                    pw["reuse_events_mentor_authored"] += 1
                                elif c0 in noms:
                                    pw["reuse_events_nominee_authored"] += 1
                                else:
                                    pw["reuse_events_other_internal_authored"] += 1
                for r in reusers:
                    if str(r).endswith("-m"):
                        pw["manager_reusers"] += 1
                    if r in mentor_deliv:
                        pw["reusers_via_mentor_msg"] += 1
                    elif r in peer_deliv:
                        pw["reusers_via_internal_msg_only"] += 1
                    else:
                        pw["reusers_via_repo_only"] += 1

        blocks_p41 = []
        seed4506_diff_p41 = []
        for seed in range(4501, 4509):
            folder = ROOT / "runs/autonomy-v16-seed4506-resume2" if seed == 4506 else analyze_v16.resolve_block_folder(seed, ROOT)
            m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            noms = m["nominees"]
            row = {"seed": seed}
            for arm in ("N", "I"):
                evs = [
                    json.loads(line)
                    for line in (folder / arm / "events.jsonl").read_text(encoding="utf-8").splitlines()
                    if json.loads(line)["round"] <= 42
                ]
                row[arm] = analyze_v16.arm_metrics(evs, noms)
            blocks_p41.append(row)
            if seed == 4506:
                seed4506_diff_p41 = [
                    i_val - n_val
                    for n_val, i_val in zip(
                        row["N"]["cumulative_completed_by_period"][:41],
                        row["I"]["cumulative_completed_by_period"][:41],
                    )
                ]

        v16_p41_sensitivity = {
            key: analyze_v16.contrast(blocks_p41, key)
            for key in (
                "completed_post_9_48",
                "completed_post_1_48",
                "reusers_1_48",
                "nominee_reusers_1_48",
                "non_nominee_staff_reusers_1_48",
            )
        }
        v16_supp = {
            "api_attempts": v16_reg["budget"]["attempts"],
            "conservative_usd": round(v16_reg["budget"]["conservative_usd"], 2),
            "pathways_by_arm": v16_pathways,
            "common_prefix_8block_p41_sensitivity": v16_p41_sensitivity,
            "block_cum_diff_trajectories": v16_cum_diff_trajectories,
            "seed4506_diff_p41": seed4506_diff_p41,
            "seed4506_stop_note": "Completed 41 post-periods in both N and I; halted at round 43 in Arm I on frozen max_observation_chars=90000 zero-truncation guard (18 artifacts, 505 open requests).",
        }
        if not v16_supp_path.exists():
            v16_supp_path.write_text(json.dumps(v16_supp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        v16_supp = load_json("research/v16_pathway_and_sensitivity_2026-11-26.json")
        v16_pathways = v16_supp["pathways_by_arm"]
        v16_p41_sensitivity = v16_supp["common_prefix_8block_p41_sensitivity"]
        v16_cum_diff_trajectories = v16_supp["block_cum_diff_trajectories"]
        seed4506_diff_p41 = v16_supp["seed4506_diff_p41"]

    mean_unused_n = round(sum(b["N"]["unused_focal_effort_share"] for b in v16["blocks"]) / len(v16["blocks"]), 4)
    mean_unused_i = round(sum(b["I"]["unused_focal_effort_share"] for b in v16["blocks"]) / len(v16["blocks"]), 4)
    mean_cum_diff = [
        round(sum(t["diff_by_period"][p] for t in v16_cum_diff_trajectories) / len(v16_cum_diff_trajectories), 3)
        for p in range(48)
    ]

    # 6. Study 3 (v2.0) prespecified metrics, execution provenance, and post-hoc funnel
    v20_blocks = v20["blocks"]
    v20_n = len(v20_blocks)
    v20_by_seed: dict[str, list[dict]] = {}
    for b in v20_run["blocks"]:
        s = b["folder"].split("seed")[1].split("-")[0]
        v20_by_seed.setdefault(s, []).append(b)
    v20_matrix_unbilled = sum(lst[-1]["unbilled_flex_429_attempts"] for lst in v20_by_seed.values())
    v20_smoke_billed = v20_run["smoke"]["calls"] - v20_run["smoke"]["unbilled_flex_429_attempts"]
    v20_matrix_billed = v20_run["final_budget"]["attempts"] - v20_smoke_billed
    v20_mean_cum_diff = [
        round(
            sum(b["I"]["cumulative_internal_completed"][p] - b["N"]["cumulative_internal_completed"][p] for b in v20_blocks)
            / v20_n,
            3,
        )
        for p in range(48)
    ]
    v20_study3 = {
        "blocks_completed_48p": v20["blocks_analysed"],
        "excluded_blocks": v20["excluded"],
        "excluded_seed5014": v20_run["excluded_seed5014"],
        "exclusion_record": v20_rec["exclusion"],
        "flex_probe_calls": v20_probe["live_api_calls"],
        "smoke_billed_attempts": v20_smoke_billed,
        "smoke_unbilled_429": v20_run["smoke"]["unbilled_flex_429_attempts"],
        "matrix_billed_attempts": v20_matrix_billed,
        "matrix_unbilled_429": v20_matrix_unbilled,
        "ledger_attempts_total": v20_run["final_budget"]["attempts"],
        "unbilled_429_total": v20_run["smoke"]["unbilled_flex_429_attempts"] + v20_matrix_unbilled,
        "conservative_flex_usd": round(v20_run["final_budget"]["conservative_usd"], 2),
        "budget_cap_usd": v20_run["final_budget"]["cap_usd"],
        "primary_P1": v20["primary_P1"],
        "secondary_Holm": v20["secondary_Holm"],
        "posthoc_inverted_sign_flip_95ci": {
            row["id"]: inverted_sign_flip_interval(row["differences"])
            for row in [{"id": "P1", **v20["primary_P1"]}, *v20["secondary_Holm"]]
        },
        "execution_checks": v20["execution_checks"],
        "descriptives_no_tests": v20["descriptives_no_tests"],
        "mean_cum_diff_by_period": v20_mean_cum_diff,
        "cross_org_reuse_totals": {
            "N": sum(b["N"]["cross_org_reuse_events"] for b in v20_blocks),
            "I": sum(b["I"]["cross_org_reuse_events"] for b in v20_blocks),
        },
        "actor_totals": {
            "e1_self_N": sum(b["N"]["e1_self"] for b in v20_blocks),
            "e1_self_I": sum(b["I"]["e1_self"] for b in v20_blocks),
            "e1_hub_N": sum(b["N"]["e1_hub"] for b in v20_blocks),
            "e1_hub_I": sum(b["I"]["e1_hub"] for b in v20_blocks),
            "staff_reusers_N": sum(b["N"]["non_nominee_staff_reusers"] for b in v20_blocks),
            "staff_reusers_I": sum(b["I"]["non_nominee_staff_reusers"] for b in v20_blocks),
        },
        "mean_internal_completed_1_48": {
            "N": round(sum(b["N"]["completed_internal_1_48"] for b in v20_blocks) / v20_n, 2),
            "I": round(sum(b["I"]["completed_internal_1_48"] for b in v20_blocks) / v20_n, 2),
        },
        "mean_internal_backlog_end": {
            "N": round(sum(b["N"]["open_backlog_internal_end"] for b in v20_blocks) / v20_n, 2),
            "I": round(sum(b["I"]["open_backlog_internal_end"] for b in v20_blocks) / v20_n, 2),
        },
        "mean_external_completed_1_48": {
            "N": round(sum(b["N"]["completed_external_1_48"] for b in v20_blocks) / v20_n, 2),
            "I": round(sum(b["I"]["completed_external_1_48"] for b in v20_blocks) / v20_n, 2),
        },
        "mean_external_backlog_end": {
            "N": round(sum(b["N"]["open_backlog_external_end"] for b in v20_blocks) / v20_n, 2),
            "I": round(sum(b["I"]["open_backlog_external_end"] for b in v20_blocks) / v20_n, 2),
        },
        "v16_posthoc_e1_baseline": v16_e1["totals"],
        "posthoc_funnel": {
            "champions_per_arm": v20_funnel["champions_per_arm"],
            "totals_by_arm": v20_funnel["totals_by_arm"],
            "champion_effort_budget_per_arm": v20_funnel["champions_per_arm"] * 48 * 4,
        },
        "posthoc_trace_audit": {
            "champion_tools_summary": v20_trace["champion_tools_summary"],
            "nonbuilder_champions_summary": v20_trace["nonbuilder_champions_summary"],
            "direct_delivery_pairs_summary": v20_trace["direct_delivery_pairs_summary"],
        },
    }

    return {
        "version_summary": version_summary,
        "probes": {
            "by_version": probe_summary,
            "initial_passed": init_passed,
            "initial_total": init_probes,
            "overall_passed": total_passed,
            "overall_total": total_probes,
        },
        "v12_funnel_aggregate": funnel["aggregate"],
        "v12_first_delivery_median": median(funnel["aggregate"]["first_delivery_post_periods"]),
        "v12_role_funnel": role_funnel,
        "v12_paired_nominee_contrasts": {
            "pairs": len(nom_offer_diffs),
            "offer_net_I_minus_N": sum(nom_offer_diffs),
            "offer_I_greater": sum(d > 0 for d in nom_offer_diffs),
            "offer_N_greater": sum(d < 0 for d in nom_offer_diffs),
            "offer_ties": sum(d == 0 for d in nom_offer_diffs),
            "reuse_net_I_minus_N": sum(nom_reuse_diffs),
            "reuse_I_greater": sum(d > 0 for d in nom_reuse_diffs),
            "reuse_N_greater": sum(d < 0 for d in nom_reuse_diffs),
            "reuse_ties": sum(d == 0 for d in nom_reuse_diffs),
        },
        "v12_contextual_delivery_audit": v12_audit_summary,
        "v12_48p_totals": cross["v12_reuse_totals"],
        "v12_replay_validation": {
            "mismatch_pairs": len(replay_val["pairs"]),
            "stored_responses_verified": sum(p["stored_responses"] for p in replay_val["pairs"]),
            "tool_invocations_in_mismatch_pairs": sum(p["tool_invocations"] for p in replay_val["pairs"]),
            "substituted_timeouts": replay_val["total_substituted"],
            "all_final_hashes_matched": replay_val["all_pairs_match"],
        },
        "post_v12_smokes": {
            "v0.13": {"post_rounds": s13["post_rounds"], "attempts": s13["api_attempts"], "usd": round(s13["conservative_usd"], 2)},
            "v0.14": {"post_rounds": s14["post_rounds"], "attempts": s14["api_attempts"], "usd": round(s14["conservative_usd"], 2)},
            "v0.15": {"post_rounds": s15["post_rounds"], "attempts": s15["api_attempts"], "usd": round(s15["conservative_usd"], 2)},
            "total_usd": round(s13["conservative_usd"] + s14["conservative_usd"] + s15["conservative_usd"], 2),
        },
        "v16_study2": {
            "blocks_completed_48p": v16["blocks_analysed"],
            "excluded_blocks": v16["excluded"],
            "api_attempts": v16_supp["api_attempts"],
            "conservative_usd": v16_supp["conservative_usd"],
            "mean_unused_effort_N": mean_unused_n,
            "mean_unused_effort_I": mean_unused_i,
            "primary_P1": v16["primary_P1"],
            "secondary_Holm": v16["secondary_Holm"],
            "prespecified_descriptives": v16["prespecified_descriptives"],
            "totals_by_arm": v16["totals_by_arm"],
            "pathways_by_arm": v16_pathways,
            "common_prefix_8block_p41_sensitivity": v16_p41_sensitivity,
            "mean_cum_diff_by_period": mean_cum_diff,
            "block_cum_diff_trajectories": v16_cum_diff_trajectories,
            "seed4506_diff_p41": seed4506_diff_p41,
            "posthoc_inverted_sign_flip_95ci": {
                row["id"]: inverted_sign_flip_interval(row["differences"])
                for row in [{"id": "P1", **v16["primary_P1"]}, *v16["secondary_Holm"]]
            },
        },
        "v20_study3": v20_study3,
        "diffusion_trajectories": {
            "v12_study1": diff_traj["v12_study1"]["arms"],
            "v16_study2": diff_traj["v16_study2"]["arms"],
            "v20_study3": diff_traj["v20_study3"]["arms"],
        },
        "raw_series_for_plots": {
            "first_delivery_post_periods": funnel["aggregate"]["first_delivery_post_periods"],
            "delivery_to_first_reuse_lags": funnel["aggregate"]["delivery_to_first_reuse_lags"],
        },
    }


def style_matplotlib() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
        "font.size": 9.5,
        "axes.titlesize": 10.5,
        "axes.titleweight": "bold",
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    })


def plot_fig1(metrics: dict) -> None:
    vs = metrics["version_summary"]
    labels = ["v0.5", "v0.6", "v0.7", "v0.8", "v0.9", "v0.10", "v0.11", "v0.12 (24p)"]
    short_labels = ["v0.5\n(n=2)", "v0.6\n(n=2)", "v0.7\n(n=6)", "v0.8\n(n=6)",
                    "v0.9\n(n=6)", "v0.10\n(n=6)", "v0.11\n(n=6)", "v0.12@24p\n(n=28)"]
    x = np.arange(len(labels))

    comp_means = [vs[k]["comp_ratio_mean"] for k in labels]
    comp_mins = [vs[k]["comp_ratio_min"] for k in labels]
    comp_maxs = [vs[k]["comp_ratio_max"] for k in labels]

    auto_means = [vs[k]["auto_share_mean"] * 100 for k in labels]
    auto_mins = [vs[k]["auto_share_min"] * 100 for k in labels]
    auto_maxs = [vs[k]["auto_share_max"] * 100 for k in labels]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 3.9), constrained_layout=True)

    # Panel A: Completion/Arrival ceiling and unused focal effort
    yerr_low = [m - lo for m, lo in zip(comp_means, comp_mins)]
    yerr_high = [hi - m for m, hi in zip(comp_means, comp_maxs)]
    ax1.axhline(1.0, color="#888888", linestyle="--", linewidth=1.0, label="New-arrival parity (1.0)")
    ax1.errorbar(x, comp_means, yerr=[yerr_low, yerr_high], fmt="o-", color="#1f5a8a",
                 ecolor="#6baed6", elinewidth=2.0, capsize=3.5, markersize=5.5,
                 label="Completed / arrivals (mean & range)")

    # Overlay unused effort for v0.9-v0.12 on twin axis
    ax1b = ax1.twinx()
    ax1b.spines["top"].set_visible(False)
    unused_x = [i for i, k in enumerate(labels) if vs[k]["unused_mean"] is not None]
    unused_y = [vs[labels[i]]["unused_mean"] * 100 for i in unused_x]
    ax1b.bar(np.array(unused_x) + 0.18, unused_y, width=0.32, color="#e68a2e", alpha=0.32,
             edgecolor="#c76b12", label="Unused focal effort (%)")
    ax1b.set_ylabel("Unused focal effort (%)", color="#b35900")
    ax1b.tick_params(axis="y", labelcolor="#b35900")
    ax1b.set_ylim(0, 65)

    ax1.set_xticks(x)
    ax1.set_xticklabels(short_labels)
    ax1.set_ylabel("Completions per arriving request")
    ax1.set_ylim(0.55, 1.30)
    ax1.set_title("A. Throughput Ceiling and Residual Effort Slack")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1b.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="lower left", frameon=True, framealpha=0.9)

    # Panel B: Automated execution share across model generations
    a_low = [m - lo for m, lo in zip(auto_means, auto_mins)]
    a_high = [hi - m for m, hi in zip(auto_means, auto_maxs)]
    ax2.axvspan(3.5, 7.5, color="#f2f4f7", zorder=0)
    ax2.errorbar(x, auto_means, yerr=[a_low, a_high], fmt="s-", color="#2b7a4b",
                 ecolor="#74c476", elinewidth=2.0, capsize=3.5, markersize=5.5,
                 label="Automated completions (% of total)")
    ax2.axvline(3.5, color="#555555", linestyle=":", linewidth=1.1)
    ax2.text(3.62, 74, "v0.9+: stricter permissions,\nrotating dictionaries &\npermissioned case access",
             fontsize=8.0, color="#333333", va="top")
    ax2.annotate("v0.12 extended to 48p:\n54/93 reuse events\nemerge after period 24",
                 xy=(7, auto_means[7]), xytext=(4.55, 33),
                 arrowprops=dict(arrowstyle="->", color="#2b7a4b", lw=1.1),
                 fontsize=8.1, bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#2b7a4b", alpha=0.9))
    ax2.set_xticks(x)
    ax2.set_xticklabels(short_labels)
    ax2.set_ylabel("Automated share of completions (%)")
    ax2.set_ylim(-4, 88)
    ax2.set_title("B. Collapse of Early Automation Under Realistic Friction")
    ax2.legend(loc="upper left", frameon=True, framealpha=0.9)

    for ext in ("pdf", "png"):
        fig.savefig(FIG_DIR / f"fig1_cross_version_ceiling.{ext}", dpi=300)
    plt.close(fig)


def plot_fig2(metrics: dict) -> None:
    rf = metrics["v12_role_funnel"]
    first_deliv = metrics["raw_series_for_plots"]["first_delivery_post_periods"]
    lags = metrics["raw_series_for_plots"]["delivery_to_first_reuse_lags"]

    fig = plt.figure(figsize=(10.8, 4.45), constrained_layout=True)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.12, 1.0], height_ratios=[1.0, 1.95])
    ax1a = fig.add_subplot(gs[0, 0])
    ax1b = fig.add_subplot(gs[1, 0])
    ax2 = fig.add_subplot(gs[:, 1])

    # Panel A1: Society-level direct-delivery gate (n=42 societies)
    soc_cats = [
        "No direct delivery\n(n=18 societies)",
        "Direct delivery\n(n=24 societies)",
    ]
    soc_reuse_pct = [0.0, 16 / 24 * 100]
    soc_labels = ["0/18", "16/24"]
    y_soc = np.arange(len(soc_cats))
    bars_soc = ax1a.barh(y_soc, soc_reuse_pct, height=0.52, color="#1f5a8a", edgecolor="#08306b")
    for bar, txt in zip(bars_soc, soc_labels):
        w = bar.get_width()
        ax1a.text(w + 1.8, bar.get_y() + bar.get_height() / 2, f"{w:.1f}% ({txt})",
                  va="center", fontsize=8.2, fontweight="bold", color="#08306b")
    ax1a.invert_yaxis()
    ax1a.set_yticks(y_soc)
    ax1a.set_yticklabels(soc_cats)
    ax1a.set_xlim(0, 96)
    ax1a.set_xlabel("Societies with verified reuse (%)")
    ax1a.set_title("A1. Direct-Delivery Gate (Society Level, v0.12)")

    # Panel A2: Actor-slot delivery and reuse by role
    slot_cats = [
        "Designated\nnominees (N, 63)",
        "Designated\nnominees (I, 63)",
        "Non-nominee\nstaff (N, 126)",
        "Non-nominee\nstaff (I, 126)",
    ]
    offered_pct = [
        rf["N"]["nominee_offered"] / 63 * 100,
        rf["I"]["nominee_offered"] / 63 * 100,
        rf["N"]["other_staff_offered"] / 126 * 100,
        rf["I"]["other_staff_offered"] / 126 * 100,
    ]
    reuse_pct = [
        rf["N"]["nominee_reused"] / 63 * 100,
        rf["I"]["nominee_reused"] / 63 * 100,
        rf["N"]["other_staff_reused"] / 126 * 100,
        rf["I"]["other_staff_reused"] / 126 * 100,
    ]
    raw_offer_labels = [
        f"{rf['N']['nominee_offered']}/63",
        f"{rf['I']['nominee_offered']}/63",
        f"{rf['N']['other_staff_offered']}/126",
        f"{rf['I']['other_staff_offered']}/126",
    ]
    raw_reuse_labels = [
        f"{rf['N']['nominee_reused']}/63",
        f"{rf['I']['nominee_reused']}/63",
        f"{rf['N']['other_staff_reused']}/126",
        f"{rf['I']['other_staff_reused']}/126",
    ]
    y_slot = np.arange(len(slot_cats))
    h = 0.36
    b_off = ax1b.barh(y_slot - h / 2, offered_pct, height=h, color="#9ecae1", edgecolor="#3182bd",
                      label="Received mentor Python tool (%)")
    b_reu = ax1b.barh(y_slot + h / 2, reuse_pct, height=h, color="#1f5a8a", edgecolor="#08306b",
                      label="Verified tool reuse (%)")
    for bar, txt in zip(b_off, raw_offer_labels):
        w = bar.get_width()
        ax1b.text(w + 0.9, bar.get_y() + bar.get_height() / 2, f"{w:.1f}% ({txt})",
                  va="center", fontsize=7.6, color="#2171b5")
    for bar, txt in zip(b_reu, raw_reuse_labels):
        w = bar.get_width()
        ax1b.text(w + 0.9, bar.get_y() + bar.get_height() / 2, f"{w:.1f}% ({txt})",
                  va="center", fontsize=7.8, fontweight="bold", color="#08306b")
    ax1b.axhline(1.5, color="#cccccc", linestyle=":", linewidth=0.9)
    ax1b.invert_yaxis()
    ax1b.set_yticks(y_slot)
    ax1b.set_yticklabels(slot_cats)
    ax1b.set_xlim(0, 48)
    ax1b.set_xlabel("Share of actor-slots (%)")
    ax1b.set_title("A2. Delivery & Reuse by Role (Actor-Slot Level)")
    ax1b.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=7.6)

    # Panel B: Timing of first delivery and lag to first reuse
    bins = np.arange(0, 50, 4)
    ax2.hist(first_deliv, bins=bins, alpha=0.65, color="#2b7a4b", edgecolor="#1b4d2e",
             label=f"First mentor delivery period (n=24, med={median(first_deliv):.0f})")
    ax2.hist(lags, bins=bins, alpha=0.65, color="#d95f02", edgecolor="#8c3b00",
             label=f"Delivery-to-first-reuse lag (n=32, med={median(lags):.0f})")
    ax2.axvspan(0, 8, color="#fde0dd", alpha=0.45, zorder=0)
    ax2.axvline(8, color="#cb181d", linestyle="--", linewidth=1.1)
    ax2.axvline(24, color="#333333", linestyle=":", linewidth=1.2)
    ax2.text(8.6, 13.4, "3–8p smoke\ncutoff", color="#a50f15", fontsize=7.9, ha="left", va="top", fontweight="bold")
    ax2.text(24.6, 8.8, "24p horizon cutoff\n(58% of reuse >24p)", color="#222222", fontsize=7.9, ha="left", va="top",
             bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#aaaaaa", alpha=0.9))
    ax2.set_xlabel("Post-intervention periods (or periods elapsed after delivery)")
    ax2.set_ylabel("Count of societies / reusers")
    ax2.set_xlim(0, 49)
    ax2.set_ylim(0, 15.2)
    ax2.set_title("B. Late Emergence and Right-Censoring of Diffusion")
    ax2.legend(loc="upper right", frameon=True, framealpha=0.95)

    for ext in ("pdf", "png"):
        fig.savefig(FIG_DIR / f"fig2_v12_reuse_funnel.{ext}", dpi=300)
    plt.close(fig)


def plot_fig3(metrics: dict) -> None:
    ctx = metrics["v12_contextual_delivery_audit"]
    probes = metrics["probes"]

    fig, axes = plt.subplots(1, 3, figsize=(10.8, 3.5), constrained_layout=True)

    # Panel A: Pretrained Skill Floor (432 capability probes)
    ax = axes[0]
    stages = ["Initial\n(pre-run)", "Post-run\nArm N", "Post-run\nArm I"]
    v09_p = [metrics["probes"]["by_version"]["v0.9"][k]["passed"] / 48 * 100 for k in ("initial", "N", "I")]
    v10_p = [metrics["probes"]["by_version"]["v0.10"][k]["passed"] / 48 * 100 for k in ("initial", "N", "I")]
    v11_p = [metrics["probes"]["by_version"]["v0.11"][k]["passed"] / 48 * 100 for k in ("initial", "N", "I")]
    xi = np.arange(3)
    w = 0.24
    ax.bar(xi - w, v09_p, width=w, color="#6baed6", edgecolor="#2171b5", label="v0.9")
    ax.bar(xi, v10_p, width=w, color="#41ab5d", edgecolor="#006d2c", label="v0.10")
    ax.bar(xi + w, v11_p, width=w, color="#fd8d3c", edgecolor="#a63603", label="v0.11")
    ax.set_xticks(xi)
    ax.set_xticklabels(stages)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Probe pass rate (% of 48)")
    p_pass, p_tot = probes["overall_passed"], probes["overall_total"]
    ax.set_title(f"A. Pretrained Skill Floor\n({p_pass}/{p_tot} = {p_pass / p_tot * 100:.1f}% pass)")
    ax.legend(loc="lower right", frameon=True)

    # Panel B: Contextual Pull-Push vs Cold Injection
    ax = axes[1]
    items = [
        "Prior case-access\ngrant by recipient\n(Arm N staff)",
        "Tool tested on\nrecipient's own org\n(v0.12 actual)",
        "Tested ONLY on\nexternal0/1\n(v0.13 T design)",
    ]
    vals = [
        ctx["arm_N_staff_with_prior_grant"] / ctx["arm_N_staff_recipients"] * 100,
        ctx["tested_on_recipient_org"] / ctx["unique_recipients"] * 100,
        ctx["tested_only_external"] / ctx["unique_recipients"] * 100,
    ]
    lbls = [
        f"{ctx['arm_N_staff_with_prior_grant']}/{ctx['arm_N_staff_recipients']}",
        f"{ctx['tested_on_recipient_org']}/{ctx['unique_recipients']}",
        f"{ctx['tested_only_external']}/{ctx['unique_recipients']}",
    ]
    colors = ["#2b7a4b", "#1f5a8a", "#cb181d"]
    yi = np.arange(len(items))
    bars = ax.barh(yi, vals, height=0.52, color=colors, alpha=0.88)
    for b, lb, val in zip(bars, lbls, vals):
        ax.text(val + 2.0, b.get_y() + b.get_height() / 2, f"{val:.1f}%\n({lb})",
                va="center", fontsize=8.0, fontweight="bold")
    ax.invert_yaxis()
    ax.set_yticks(yi)
    ax.set_yticklabels(items)
    ax.set_xlim(0, 118)
    ax.set_xlabel("Share of observed v0.12 recipients (%)")
    ax.set_title("B. Contextual Exchange vs\nSurrogate Cold Injection")

    # Panel C: Statistical power collapse under realistic cold conversion
    ax = axes[2]
    # Simulated power of the v0.13 24-block sign-flip test (icc=0.3, k=3), 20,000 replicates per point.
    # Values are the output of scripts/posthoc_v13_power_recheck.py (seed 1), rounded to two decimals.
    pT_grid = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35]
    pow_pC03 = [0.14, 0.42, 0.67, 0.85, 0.94, 0.98]
    pow_pC05 = [0.07, 0.26, 0.49, 0.71, 0.86, 0.94]
    ax.axhline(0.80, color="#888888", linestyle="--", linewidth=1.0, label="0.80 target power")
    ax.plot([p * 100 for p in pT_grid], pow_pC03, "o-", color="#1f5a8a", linewidth=1.8, label="Baseline p_C = 3%")
    ax.plot([p * 100 for p in pT_grid], pow_pC05, "s--", color="#cb181d", linewidth=1.8, label="Endogenous p_C = 5%")
    ax.axvspan(10, 16, color="#fde0dd", alpha=0.45)
    ax.text(13, 0.88, "Cold-push\nzone", color="#a50f15", fontsize=7.8, ha="center")
    ax.set_xlabel("Recipient conversion rate p_T (%)")
    ax.set_ylabel("Two-sided sign-flip power (24 blocks)")
    ax.set_ylim(0, 1.05)
    ax.set_xlim(8, 37)
    ax.set_title("C. Power Fragility Under\nCold-Delivery Friction")
    ax.legend(loc="lower right", frameon=True, fontsize=7.6)

    for ext in ("pdf", "png"):
        fig.savefig(FIG_DIR / f"fig3_design_pitfalls.{ext}", dpi=300)
    plt.close(fig)


def plot_fig4(metrics: dict) -> None:
    st2 = metrics["v16_study2"]
    tot_n = st2["totals_by_arm"]["N"]
    tot_i = st2["totals_by_arm"]["I"]
    pw_n = st2["pathways_by_arm"]["N"]
    pw_i = st2["pathways_by_arm"]["I"]

    fig, axes = plt.subplots(1, 3, figsize=(10.9, 3.65), constrained_layout=True)

    # Panel A: Cumulative I - N completion trajectory (D1 Payback)
    ax = axes[0]
    periods = np.arange(1, 49)
    ax.axvspan(1, 8, color="#fde0dd", alpha=0.45, zorder=0, label="Support window (30u deducted)")
    ax.axhline(0, color="#666666", linestyle="--", linewidth=1.0)
    ax.axvline(8, color="#cb181d", linestyle=":", linewidth=1.0)
    for idx, tr in enumerate(st2["block_cum_diff_trajectories"]):
        lbl = "Completed blocks (n=7)" if idx == 0 else None
        ax.plot(periods, tr["diff_by_period"], color="#9ecae1", linewidth=1.1, alpha=0.75, label=lbl)
    if st2["seed4506_diff_p41"]:
        ax.plot(
            np.arange(1, len(st2["seed4506_diff_p41"]) + 1),
            st2["seed4506_diff_p41"],
            color="#74c476",
            linestyle="--",
            linewidth=1.2,
            alpha=0.9,
            label="Seed 4506 (to p=41 cap)",
        )
    ax.plot(periods, st2["mean_cum_diff_by_period"], color="#08306b", linewidth=2.4, label="7-block mean (I - N)")
    ax.set_xlim(1, 48)
    ax.set_ylim(-38, 22)
    ax.set_xlabel("Post-intervention period")
    ax.set_ylabel("Cumulative completions (I - N)")
    ax.set_title("A. Training-Time Displacement\n& Payback Trajectory (D1)")
    ax.legend(loc="lower left", frameon=True, fontsize=7.3)

    # Panel B: Cross-author reusers by organizational role (S2-S4)
    ax = axes[1]
    roles = [
        "Designated\ntrainees (S3)\n(21 slots)",
        "Non-trainee\nstaff (S4)\n(42 slots)",
        "Agency\nmanagers\n(21 slots)",
        "All internal\nactors (S2)\n(84 slots)",
    ]
    n_pct = [
        tot_n["nominee_reusers_1_48"] / 21 * 100,
        tot_n["non_nominee_staff_reusers_1_48"] / 42 * 100,
        pw_n["manager_reusers"] / 21 * 100,
        tot_n["reusers_1_48"] / 84 * 100,
    ]
    i_pct = [
        tot_i["nominee_reusers_1_48"] / 21 * 100,
        tot_i["non_nominee_staff_reusers_1_48"] / 42 * 100,
        pw_i["manager_reusers"] / 21 * 100,
        tot_i["reusers_1_48"] / 84 * 100,
    ]
    n_cnt = [tot_n["nominee_reusers_1_48"], tot_n["non_nominee_staff_reusers_1_48"], pw_n["manager_reusers"], tot_n["reusers_1_48"]]
    i_cnt = [tot_i["nominee_reusers_1_48"], tot_i["non_nominee_staff_reusers_1_48"], pw_i["manager_reusers"], tot_i["reusers_1_48"]]

    yi = np.arange(len(roles))
    h = 0.35
    b_n = ax.barh(yi - h / 2, n_pct, height=h, color="#bdd7e7", edgecolor="#3182bd", label="Arm N (No program)")
    b_i = ax.barh(yi + h / 2, i_pct, height=h, color="#1f5a8a", edgecolor="#08306b", label="Arm I (Program)")
    for b, c in zip(b_n, n_cnt):
        ax.text(b.get_width() + 1.2, b.get_y() + b.get_height() / 2, f"{b.get_width():.1f}% ({c})",
                va="center", fontsize=7.6, color="#2171b5")
    for b, c in zip(b_i, i_cnt):
        ax.text(b.get_width() + 1.2, b.get_y() + b.get_height() / 2, f"{b.get_width():.1f}% ({c})",
                va="center", fontsize=7.6, fontweight="bold", color="#08306b")
    ax.invert_yaxis()
    ax.set_yticks(yi)
    ax.set_yticklabels(roles)
    ax.set_xlim(0, 76)
    ax.set_ylim(4.15, -0.55)
    ax.set_xlabel("Actors with verified reuse (%)")
    ax.set_title("B. Reuse by Role\n(S2-S4 inconclusive)")
    ax.legend(loc="lower right", ncol=2, frameon=True, fontsize=7.1)

    # Panel C: Automated completions by source across 7 completed blocks
    ax = axes[2]
    arms_x = np.arange(2)
    mentor_ev = [pw_n["reuse_events_mentor_authored"], pw_i["reuse_events_mentor_authored"]]
    peer_ev = [
        pw_n["reuse_events_nominee_authored"] + pw_n["reuse_events_other_internal_authored"],
        pw_i["reuse_events_nominee_authored"] + pw_i["reuse_events_other_internal_authored"],
    ]
    self_ev = [tot_n["self_tool_events_1_48"], tot_i["self_tool_events_1_48"]]
    wf_ev = [pw_n["workflow_completions"], pw_i["workflow_completions"]]

    w = 0.50
    ax.bar(arms_x, mentor_ev, width=w, color="#1f5a8a", label="Cross-author: alumnus tool")
    b2_bot = np.array(mentor_ev)
    ax.bar(arms_x, peer_ev, width=w, bottom=b2_bot, color="#6baed6", label="Cross-author: internal peer")
    b3_bot = b2_bot + np.array(peer_ev)
    ax.bar(arms_x, self_ev, width=w, bottom=b3_bot, color="#e68a2e", label="Self-authored Python tool")
    b4_bot = b3_bot + np.array(self_ev)
    ax.bar(arms_x, wf_ev, width=w, bottom=b4_bot, color="#a1d99b", label="Reusable AI workflow")

    totals = b4_bot + np.array(wf_ev)
    for xi, tot in zip(arms_x, totals):
        ax.text(xi, tot + 5, f"Total: {int(tot)}", ha="center", fontsize=8.3, fontweight="bold")

    ax.set_xticks(arms_x)
    ax.set_xticklabels(["Arm N\n(7 societies)", "Arm I\n(7 societies)"])
    ax.set_ylim(0, 335)
    ax.set_ylabel("Verified automated completions")
    ax.set_title("C. Completions by Tool Author\n(post hoc, not tested)")
    ax.legend(loc="upper right", frameon=True, fontsize=7.2)

    for ext in ("pdf", "png"):
        fig.savefig(FIG_DIR / f"fig4_v16_highload_results.{ext}", dpi=300)
    plt.close(fig)


def plot_fig5(metrics: dict) -> None:
    st3 = metrics["v20_study3"]
    pf_n = st3["posthoc_funnel"]["totals_by_arm"]["N"]
    pf_i = st3["posthoc_funnel"]["totals_by_arm"]["I"]
    ch_n = pf_n["tools_by_author_class"]["champion"]
    ch_i = pf_i["tools_by_author_class"]["champion"]
    rm_n = pf_n["reuse_events_author_to_user"]
    rm_i = pf_i["reuse_events_author_to_user"]
    ws_ops = pf_i["workshop_units_by_operation"]
    ws_granted = st3["descriptives_no_tests"]["totals_by_arm"]["I"]["workshop_units_granted"]
    ws_spent = st3["descriptives_no_tests"]["totals_by_arm"]["I"]["workshop_units_spent"]

    fig, axes = plt.subplots(1, 3, figsize=(11.1, 3.75), constrained_layout=True)

    # Panel A: Champion-built Python tool funnel across 19 blocks (post hoc, not tested)
    ax = axes[0]
    stage_keys = ["created", "worked_for_author", "offered", "reached_someone", "correct_use_by_other"]
    stage_labels = [
        "Created\n(any period)",
        "Solved task\nfor author",
        "Offered (msg /\npub / exchange)",
        "Reached\nanother actor",
        "Verified reuse\nby colleague",
    ]
    vals_n = [ch_n[k] for k in stage_keys]
    vals_i = [ch_i[k] for k in stage_keys]
    yi = np.arange(len(stage_keys))
    h = 0.35
    b_n = ax.barh(yi - h / 2, vals_n, height=h, color="#bdd7e7", edgecolor="#3182bd", label="Arm N (19 socs.)")
    b_i = ax.barh(yi + h / 2, vals_i, height=h, color="#1f5a8a", edgecolor="#08306b", label="Arm I (19 socs.)")
    for b, c in zip(b_n, vals_n):
        ax.text(b.get_width() + 0.45, b.get_y() + b.get_height() / 2, f"{c}", va="center", fontsize=7.9, color="#2171b5")
    for b, c in zip(b_i, vals_i):
        ax.text(b.get_width() + 0.45, b.get_y() + b.get_height() / 2, f"{c}", va="center", fontsize=7.9, fontweight="bold", color="#08306b")
    ax.invert_yaxis()
    ax.set_yticks(yi)
    ax.set_yticklabels(stage_labels)
    ax.set_xlim(0, 27.5)
    ax.set_xlabel("Champion-authored Python tools (count)")
    ax.set_title("A. Champion-Tool Funnel\n(post hoc, not tested)")
    ax.legend(loc="lower right", frameon=True, fontsize=7.4)

    # Panel B: Cross-author reuse events by author -> user pathway (post hoc, not tested)
    ax = axes[1]
    arms_x = np.arange(2)
    alum_to_champ = [rm_n.get("alumnus->champion", 0), rm_i.get("alumnus->champion", 0)]
    alum_to_other = [rm_n.get("alumnus->other_internal", 0), rm_i.get("alumnus->other_internal", 0)]
    champ_to_int = [
        rm_n.get("champion->other_internal", 0) + rm_n.get("champion->champion", 0),
        rm_i.get("champion->other_internal", 0) + rm_i.get("champion->champion", 0),
    ]
    other_to_int = [
        rm_n.get("other_internal->other_internal", 0) + rm_n.get("other_internal->champion", 0),
        rm_i.get("other_internal->other_internal", 0) + rm_i.get("other_internal->champion", 0),
    ]
    w = 0.48
    ax.bar(arms_x, alum_to_champ, width=w, color="#1f5a8a", label="Alumnus \u2192 Champion")
    bot1 = np.array(alum_to_champ)
    ax.bar(arms_x, alum_to_other, width=w, bottom=bot1, color="#6baed6", label="Alumnus \u2192 Other staff/mgr")
    bot2 = bot1 + np.array(alum_to_other)
    ax.bar(arms_x, champ_to_int, width=w, bottom=bot2, color="#2b7a4b", label="Champion \u2192 Focal peer")
    bot3 = bot2 + np.array(champ_to_int)
    ax.bar(arms_x, other_to_int, width=w, bottom=bot3, color="#e68a2e", label="Other focal \u2192 Focal")
    totals = bot3 + np.array(other_to_int)
    for xi, tot in zip(arms_x, totals):
        ax.text(xi, tot + 4, f"Total: {int(tot)}", ha="center", fontsize=8.3, fontweight="bold")
    ax.annotate(
        "134/180 events:\nalumnus lecture tools\nrun by champions",
        xy=(0.76, 68),
        xytext=(-0.42, 86),
        arrowprops=dict(arrowstyle="->", color="#08306b", lw=1.1),
        fontsize=7.5,
        bbox=dict(boxstyle="round,pad=0.26", fc="white", ec="#1f5a8a", alpha=0.95),
    )
    ax.set_xlim(-0.48, 1.45)
    ax.set_xticks(arms_x)
    ax.set_xticklabels(["Arm N\n(19 societies)", "Arm I\n(19 societies)"])
    ax.set_ylim(0, 218)
    ax.set_ylabel("Verified cross-author reuse events")
    ax.set_title("B. Reuse by Author \u2192 User\n(post hoc, not tested)")
    ax.legend(loc="upper left", frameon=True, fontsize=7.1)

    # Panel C: Allocation of the 570 granted workshop_effort units in Arm I (post hoc breakdown)
    ax = axes[2]
    ws_inspect = ws_ops.get("inspect", 0)
    ws_learn = ws_ops.get("ask_ai", 0) + ws_ops.get("read_reference", 0) + ws_ops.get("retrieve", 0)
    ws_tool = (
        ws_ops.get("write_artifact", 0)
        + ws_ops.get("prepare_artifact", 0)
        + ws_ops.get("test_artifact", 0)
        + ws_ops.get("invest_work", 0)
    )
    ws_unused = ws_granted - ws_spent
    cats = [
        "Own-agency\ncase inspect",
        "Ask AI / ref.\n& retrieve",
        "Write / prep /\ntest & invest",
        "Expired\nunused",
    ]
    u_vals = [ws_inspect, ws_learn, ws_tool, ws_unused]
    u_pct = [u / ws_granted * 100 for u in u_vals]
    u_colors = ["#d95f02", "#6baed6", "#2b7a4b", "#bdbdbd"]
    yi_c = np.arange(len(cats))
    bars_c = ax.barh(yi_c, u_pct, height=0.52, color=u_colors, edgecolor="#444444", linewidth=0.7)
    u_notes = [
        f"{ws_inspect}u ({ws_inspect / ws_granted * 100:.1f}%)",
        f"{ws_learn}u ({ws_learn / ws_granted * 100:.1f}%)",
        f"{ws_tool}u ({ws_ops.get('write_artifact', 0)}u write)",
        f"{ws_unused}u ({ws_unused / ws_granted * 100:.1f}%)",
    ]
    for b, note in zip(bars_c, u_notes):
        ax.text(b.get_width() + 1.2, b.get_y() + b.get_height() / 2, note, va="center", fontsize=7.6, fontweight="bold")
    ax.invert_yaxis()
    ax.set_yticks(yi_c)
    ax.set_yticklabels(cats)
    ax.set_xlim(0, 68)
    ax.set_xlabel("Share of 570 granted workshop units (%)")
    ax.set_title(f"C. Arm I Workshop Budget\n(spent {ws_spent}/{ws_granted} = {ws_spent / ws_granted * 100:.1f}%; post hoc)")

    for ext in ("pdf", "png"):
        fig.savefig(FIG_DIR / f"fig5_v20_second_gen_results.{ext}", dpi=300)
    plt.close(fig)


def plot_fig6(metrics: dict) -> None:
    dt = metrics["diffusion_trajectories"]
    periods = np.arange(1, 49)

    fig, axes = plt.subplots(1, 3, figsize=(11.4, 4.55), sharey=True)
    fig.subplots_adjust(left=0.06, right=0.985, top=0.75, bottom=0.21, wspace=0.10)

    c_no = "#f06a1a"   # No program (orange)
    c_yes = "#1a73e8"  # With program (blue)
    c_ref = "#8c8c8c"  # Alumnus lecture reference (grey)

    fig.text(
        0.06, 0.955,
        "Cross-author tool reuse emerges long after training ends",
        fontsize=12.5, fontweight="bold", color="#111111", ha="left", va="top",
    )
    fig.text(
        0.06, 0.895,
        "Each curve shows the cumulative share (%) of 48-period reuse occurring by each period (post hoc, descriptive)",
        fontsize=8.6, color="#555555", ha="left", va="top",
    )

    def norm_pct(series):
        arr = np.asarray(series, dtype=float)
        end = arr[-1]
        return (arr / end * 100.0) if end > 0 else np.zeros_like(arr)

    def decorate(ax, title_text: str):
        ax.axvspan(1, 8, color="#f0f1f3", zorder=0)
        ax.axvline(24, color="#9a9a9a", linestyle="--", linewidth=0.95, zorder=1)
        ax.set_xlim(1, 48)
        ax.set_ylim(0, 100)
        ax.set_xticks([1, 8, 16, 24, 32, 40, 48])
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.grid(axis="y", color="#e5e7eb", linewidth=0.65, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#c8ccd0")
        ax.spines["bottom"].set_color("#c8ccd0")
        ax.tick_params(axis="both", colors="#444444", length=0, pad=5, labelsize=8.3)
        ax.set_xlabel("Periods after program start", fontsize=8.8, color="#444444", labelpad=6)
        ax.text(0.0, 1.095, title_text, transform=ax.transAxes,
                fontsize=9.6, fontweight="bold", color="#111111", ha="left", va="bottom")
        ax.text(4.5, 102.2, "Training", fontsize=7.6, color="#666666", ha="center", va="bottom", clip_on=False)
        ax.text(24.8, 102.2, "Period 24", fontsize=7.6, color="#666666", ha="left", va="bottom", clip_on=False)

    # Panel A: Study 1 (v0.12, slack L0=0.5, 21 right-censored pairs; Nelson-Aalen MCF)
    ax = axes[0]
    decorate(ax, "A. Study 1 · Slack workload")
    s1 = dt["v12_study1"]
    s1_n_raw = s1["N"]["nelson_aalen_cum_events_per_soc"]
    s1_i_raw = s1["I"]["nelson_aalen_cum_events_per_soc"]
    s1_n = norm_pct(s1_n_raw)
    s1_i = norm_pct(s1_i_raw)
    ax.plot(periods, s1_n, "-", color=c_no, linewidth=2.0, zorder=3,
            label=f"No program ({s1_n_raw[-1]:.1f} per society)")
    ax.plot(periods, s1_i, "-", color=c_yes, linewidth=2.1, zorder=4,
            label=f"With program ({s1_i_raw[-1]:.1f} per society)")
    ax.plot(24, s1_n[23], "o", color=c_no, markersize=5.5, markeredgecolor="white", markeredgewidth=1.1, zorder=5)
    ax.plot(24, s1_i[23], "o", color=c_yes, markersize=5.5, markeredgecolor="white", markeredgewidth=1.1, zorder=5)
    ax.text(22.6, s1_i[23] + 4.5, f"{s1_i[23]:.0f}% by period 24", fontsize=7.8, color="#222222", ha="right", va="bottom")
    ax.text(25.3, s1_n[23] - 4.0, f"{s1_n[23]:.0f}% by period 24", fontsize=7.8, color="#222222", ha="left", va="top")
    ax.set_ylabel("Cumulative reuse (% of 48-period total)", fontsize=8.8, color="#444444", labelpad=6)
    ax.legend(loc="upper left", bbox_to_anchor=(0.01, 0.99), frameon=False, fontsize=7.6, handlelength=1.8, labelspacing=0.4)

    # Panel B: Study 2 (v0.16, overload L2=1.5, 7 completed pairs)
    ax = axes[1]
    decorate(ax, "B. Study 2 · Overload")
    s2 = dt["v16_study2"]
    s2_n_raw = s2["N"]["cum_events_total"]
    s2_i_raw = s2["I"]["cum_events_total"]
    s2_n = norm_pct(s2_n_raw)
    s2_i = norm_pct(s2_i_raw)
    ax.plot(periods, s2_n, "-", color=c_no, linewidth=2.0, zorder=3,
            label=f"No program ({int(s2_n_raw[-1])} events)")
    ax.plot(periods, s2_i, "-", color=c_yes, linewidth=2.1, zorder=4,
            label=f"With program ({int(s2_i_raw[-1])} events)")
    ax.plot(24, s2_n[23], "o", color=c_no, markersize=5.5, markeredgecolor="white", markeredgewidth=1.1, zorder=5)
    ax.plot(24, s2_i[23], "o", color=c_yes, markersize=5.5, markeredgecolor="white", markeredgewidth=1.1, zorder=5)
    ax.text(22.6, s2_i[23] + 4.2, f"{s2_i[23]:.0f}% by period 24", fontsize=7.8, color="#222222", ha="right", va="bottom")
    ax.text(25.3, s2_n[23] - 4.2, f"{s2_n[23]:.0f}% by period 24", fontsize=7.8, color="#222222", ha="left", va="top")
    ax.legend(loc="upper left", bbox_to_anchor=(0.01, 0.99), frameon=False, fontsize=7.6, handlelength=1.8, labelspacing=0.4)

    # Panel C: Study 3 (v2.0, calibrated L1=1.125, 19 completed pairs; staff-built tools vs alumnus ref)
    ax = axes[2]
    decorate(ax, "C. Study 3 · Alumni also carry workload")
    s3 = dt["v20_study3"]
    s3_n_raw = s3["N"]["cum_events_non_alumnus"]
    s3_i_raw = s3["I"]["cum_events_non_alumnus"]
    s3_a_raw = s3["I"]["cum_events_alumnus"]
    s3_n = norm_pct(s3_n_raw)
    s3_i = norm_pct(s3_i_raw)
    s3_a = norm_pct(s3_a_raw)
    ax.plot(periods, s3_n, "-", color=c_no, linewidth=2.0, zorder=3,
            label=f"No program · staff-built tools ({int(s3_n_raw[-1])} events)")
    ax.plot(periods, s3_i, "-", color=c_yes, linewidth=2.1, zorder=4,
            label=f"With program · staff-built tools ({int(s3_i_raw[-1])} events)")
    ax.plot(periods, s3_a, "--", color=c_ref, linewidth=1.45, zorder=2,
            label=f"Ref.: alumnus lecture tools ({int(s3_a_raw[-1])} events)")
    ax.plot(24, s3_n[23], "o", color=c_no, markersize=5.5, markeredgecolor="white", markeredgewidth=1.1, zorder=5, clip_on=False)
    ax.plot(24, s3_i[23], "o", color=c_yes, markersize=5.5, markeredgecolor="white", markeredgewidth=1.1, zorder=5)
    ax.plot(24, s3_a[23], "o", color=c_ref, markersize=4.6, markeredgecolor="white", markeredgewidth=1.0, zorder=5)
    ax.text(22.6, s3_a[23] + 4.5, f"{s3_a[23]:.0f}% (alumnus)", fontsize=7.4, color="#666666", ha="right", va="bottom")
    ax.text(
        22.4, s3_i[23] + 1.5, f"{s3_i[23]:.0f}% by period 24",
        fontsize=7.6, color="#222222", ha="right", va="bottom",
        bbox=dict(facecolor="white", edgecolor="none", alpha=0.82, pad=0.6), zorder=6,
    )
    ax.text(
        25.2, 5.2, f"{s3_n[23]:.0f}% by period 24",
        fontsize=7.5, color="#222222", ha="left", va="bottom",
        bbox=dict(facecolor="white", edgecolor="none", alpha=0.82, pad=0.6), zorder=6,
    )
    ax.legend(
        loc="upper left", bbox_to_anchor=(0.01, 0.99),
        frameon=True, facecolor="white", edgecolor="none", framealpha=0.84,
        fontsize=7.25, handlelength=1.8, labelspacing=0.35, borderpad=0.25,
    )

    fig.text(
        0.06, 0.025,
        "Study 1: censoring-adjusted Nelson–Aalen MCF (risk set Y1 = 21, Y24 = 18, Y48 = 7 pairs/arm); Studies 2–3: totals over completed pairs (7 and 19).\n"
        "Studies 1–2 show all cross-author reuse; Study 3 compares staff-built tools only, with alumnus guest-lecture tools shown as a dashed reference.",
        fontsize=7.4, color="#666666", ha="left", va="bottom", linespacing=1.35,
    )

    for ext in ("pdf", "png"):
        fig.savefig(FIG_DIR / f"fig6_cumulative_diffusion.{ext}", dpi=300)
    plt.close(fig)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    style_matplotlib()
    metrics = compute_metrics()
    out_json = PAPER_DIR / "manuscript_metrics.json"
    out_json.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    plot_fig1(metrics)
    plot_fig2(metrics)
    plot_fig3(metrics)
    plot_fig4(metrics)
    plot_fig5(metrics)
    plot_fig6(metrics)
    tex_path = PAPER_DIR / "manuscript.tex"
    if tex_path.exists():
        bundle = PAPER_DIR / "arxiv_submission.zip"
        with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tex_path, arcname="manuscript.tex")
            for pdf in sorted(FIG_DIR.glob("*.pdf")):
                zf.write(pdf, arcname=f"figures/{pdf.name}")
        print("Generated:", bundle)
    print("Generated:", out_json)
    for f in sorted(FIG_DIR.glob("*")):
        print("Generated:", f)


if __name__ == "__main__":
    main()
