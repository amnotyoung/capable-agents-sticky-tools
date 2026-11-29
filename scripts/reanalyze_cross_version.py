"""Read-only cross-version re-aggregation of saved runs (v0.5-v0.12).

No model/API call, no simulation and no change to any saved run. It reads
``runs/*/{N,I}/summary*.json`` and ``events.jsonl`` and writes one JSON file.

    python3 scripts/reanalyze_cross_version.py \
        --output research/cross_version_reanalysis_2026-11-11.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"

EARLY = [
    ("v0.5", "autonomy-v05-12agents-01-resume3"),
    ("v0.6", "autonomy-v06-12agents-01"),
    *[(f"v0.{v}", f"autonomy-v{v:02d}-seed{s}") for v in (7, 8, 9) for s in (101, 202, 303)],
    ("v0.10", "autonomy-v10-seed101"),
    ("v0.10", "autonomy-v10-seed202"),
    ("v0.10", "autonomy-v10-seed303-resume1"),
    *[("v0.11", f"autonomy-v11-seed{s}") for s in (101, 202, 303)],
]
# Pairs whose stored replay did not match (see v12_replay_diagnosis_2026-10-18).
V12_REPLAY_MISMATCH = {("A", 4102), ("B", 4103), ("C", 4102), ("E", 4102)}
CUTOFF_PERIODS = 24


def load(path: Path):
    with path.open() as handle:
        return json.load(handle)


def events(path: Path):
    with path.open() as handle:
        for line in handle:
            yield json.loads(line)


def arm_row(summary: dict, event_path: Path) -> dict:
    arrivals = sum(1 for e in events(event_path) if e.get("kind") == "service_request_arrived")
    done = summary.get("completed_service_requests")
    remaining = summary.get("focal_remaining_effort")
    spent = summary.get("focal_nontransfer_effort")
    unused = None
    if remaining is not None and spent is not None and remaining + spent:
        unused = round(remaining / (remaining + spent), 4)
    automated = summary.get("automated_successes") or 0
    return {
        "arrivals": arrivals,
        "completed": done,
        "completed_per_arrival": round(done / arrivals, 4) if arrivals else None,
        "backlog": summary.get("backlog"),
        "direct_successes": summary.get("direct_successes"),
        "automated_successes": automated,
        "automated_share": round(automated / done, 4) if done else None,
        "reviewed_ai_successes": summary.get("reviewed_ai_successes"),
        "python_artifacts_created": summary.get("python_artifacts_created"),
        "verified_reuse_events": summary.get("verified_reuse_events"),
        "focal_unused_effort_fraction": unused,
    }


def early_table() -> list[dict]:
    rows = []
    for version, name in EARLY:
        for arm in ("N", "I"):
            base = RUNS / name / arm
            row = {"version": version, "run": name, "arm": arm}
            row.update(arm_row(load(base / "summary.json"), base / "events.jsonl"))
            rows.append(row)
    return rows


def v12_tables() -> tuple[list[dict], list[dict]]:
    at24, reuse = [], []
    for variant in "ABCDE":
        for seed in range(4101, 4109):
            for arm in ("N", "I"):
                base = RUNS / f"autonomy-v12-{variant}-seed{seed}" / arm
                tag = {
                    "variant": variant,
                    "seed": seed,
                    "arm": arm,
                    "replay_mismatch_pair": (variant, seed) in V12_REPLAY_MISMATCH,
                }
                if (base / "summary-24.json").exists():
                    s24 = load(base / "summary-24.json")
                    # Arrivals in the 24-period window: 3 organisations x 2 x 24.
                    done = s24.get("completed_service_requests")
                    remaining = s24.get("focal_remaining_effort")
                    spent = s24.get("focal_nontransfer_effort")
                    at24.append({
                        **tag,
                        "completed": done,
                        "completed_per_144_arrivals": round(done / 144, 4),
                        "backlog": s24.get("backlog"),
                        "automated_successes": s24.get("automated_successes"),
                        "verified_reuse_events": s24.get("verified_reuse_events"),
                        "focal_unused_effort_fraction": round(remaining / (remaining + spent), 4),
                    })
                if not (base / "summary-48.json").exists():
                    continue
                s48 = load(base / "summary-48.json")
                ids = set(s48.get("verified_reuse_event_ids", []))
                first_round = None
                found, automated = [], []
                for e in events(base / "events.jsonl"):
                    if first_round is None and e.get("round") is not None:
                        first_round = e["round"]
                    if e.get("id") in ids:
                        found.append({"round": e["round"], "actor": e.get("actor")})
                    if (e.get("kind") == "service_result" and e.get("correct")
                            and e.get("method") not in ("submit", "submit_ai", None)):
                        automated.append(e["round"])
                cutoff_round = first_round + CUTOFF_PERIODS  # first round after 24 post periods
                reuse.append({
                    **tag,
                    "completed_48": s48.get("completed_service_requests"),
                    "automated_successes_48": s48.get("automated_successes"),
                    "first_post_round": first_round,
                    "reuse_events": found,
                    "reuse_total": len(found),
                    "reuse_after_24_periods": sum(1 for f in found if f["round"] >= cutoff_round),
                    "distinct_reusers": sorted({f["actor"] for f in found}),
                    "first_automated_round": min(automated) if automated else None,
                })
    return at24, reuse


def totals(rows: list[dict]) -> dict:
    return {
        "arms": len(rows),
        "reuse_total": sum(r["reuse_total"] for r in rows),
        "reuse_after_24_periods": sum(r["reuse_after_24_periods"] for r in rows),
        "reuse_in_N": sum(r["reuse_total"] for r in rows if r["arm"] == "N"),
        "reuse_in_I": sum(r["reuse_total"] for r in rows if r["arm"] == "I"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    at24, reuse = v12_tables()
    result = {
        "as_of": "2026-11-11",
        "scope": "Read-only re-aggregation of saved runs. No model/API call, no simulation, "
                 "no change to frozen sources or original results.",
        "interpretation_boundary": [
            "Versions differ in several rules at once; cross-version rows are not causal contrasts.",
            "v0.12 48-period pairs are spread over variants A-E; no per-variant effect is estimated.",
            "Four of the seven 48-period pairs carry the stored replay-mismatch flag.",
            "N/I reuse counts come from few societies and are descriptive only.",
        ],
        "v05_to_v11": early_table(),
        "v12_at_24_periods": at24,
        "v12_reuse_timing_48_periods": reuse,
        "v12_reuse_totals": {
            "all_48_period_arms": totals(reuse),
            "replay_passed_pairs_only": totals([r for r in reuse if not r["replay_mismatch_pair"]]),
        },
    }
    out = Path(args.output)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["v12_reuse_totals"], ensure_ascii=False))


if __name__ == "__main__":
    main()
