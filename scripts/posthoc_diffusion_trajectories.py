"""POST HOC, NOT PRESPECIFIED: period-by-period cumulative cross-author reuse trajectories (N vs I).

Read-only over frozen/preserved repository records; makes zero model/API calls and
never modifies any frozen file. Produces a standalone frozen JSON so manuscript builds
do not depend on local iCloud residency of raw run logs.

Usage:
    /opt/homebrew/bin/python3 scripts/posthoc_diffusion_trajectories.py \
        --output research/diffusion_trajectories_2026-12-01.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import analyze_v20 as A  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_v12_trajectories() -> dict:
    funnel_path = ROOT / "research/v12_reuse_funnel_2026-11-11.json"
    funnel = json.loads(funnel_path.read_text(encoding="utf-8"))
    socs = funnel["societies"]
    # Post-period = round - 1 (range 1..48). Each society is observed through last_post = last_round - 1.
    out = {}
    for arm in ("N", "I"):
        arm_socs = [s for s in socs if s["arm"] == arm]
        at_risk_by_p = []
        events_by_p = []
        rate_by_p = []
        cum_expected_events_per_soc = []  # Nelson-Aalen style cumulative mean events per active society
        cum_active_rate = 0.0
        # Also track the 7 pairs (7 societies per arm) that completed all 48 post-periods
        full48_socs = [s for s in arm_socs if (s["last_round"] - 1) >= 48]
        full48_events_by_p = []
        full48_cum_events = []
        full48_cum_soc_ever = []
        running_full48 = 0
        # Also raw cumulative events across all 21 right-censored societies
        raw_cum_events = []
        running_raw = 0
        # Cumulative share of societies ever reusing among those active / Kaplan-Meier 1 - S(t)
        km_surv = 1.0
        km_cdf = []
        first_reuse_p = {}
        for idx, s in enumerate(arm_socs):
            r_post = sorted(r - 1 for r in s["reuse_rounds"] if 1 <= (r - 1) <= 48)
            first_reuse_p[idx] = r_post[0] if r_post else None

        for p in range(1, 49):
            active = [s for s in arm_socs if (s["last_round"] - 1) >= p]
            ev_p = sum(1 for s in arm_socs for r in s["reuse_rounds"] if (r - 1) == p)
            n_act = len(active)
            rate = ev_p / n_act if n_act else 0.0
            cum_active_rate += rate
            running_raw += ev_p
            at_risk_by_p.append(n_act)
            events_by_p.append(ev_p)
            rate_by_p.append(round(rate, 4))
            cum_expected_events_per_soc.append(round(cum_active_rate, 4))
            raw_cum_events.append(running_raw)

            # Kaplan-Meier for time to first cross-author reuse in society
            at_risk_first = sum(
                1 for idx, s in enumerate(arm_socs)
                if (s["last_round"] - 1) >= p and (first_reuse_p[idx] is None or first_reuse_p[idx] >= p)
            )
            new_first = sum(1 for idx, s in enumerate(arm_socs) if first_reuse_p[idx] == p)
            if at_risk_first > 0:
                km_surv *= (1.0 - new_first / at_risk_first)
            km_cdf.append(round(1.0 - km_surv, 4))

            ev_f48 = sum(1 for s in full48_socs for r in s["reuse_rounds"] if (r - 1) == p)
            running_full48 += ev_f48
            full48_events_by_p.append(ev_f48)
            full48_cum_events.append(running_full48)
            full48_cum_soc_ever.append(
                sum(1 for s in full48_socs if any(1 <= (r - 1) <= p for r in s["reuse_rounds"]))
            )

        out[arm] = {
            "societies_total": len(arm_socs),
            "societies_full48": len(full48_socs),
            "at_risk_by_period": at_risk_by_p,
            "events_by_period": events_by_p,
            "raw_cum_events_by_period": raw_cum_events,
            "nelson_aalen_cum_events_per_soc": cum_expected_events_per_soc,
            "km_ever_reused_share": km_cdf,
            "full48_cum_events_by_period": full48_cum_events,
            "full48_mean_cum_events_per_soc": [round(x / len(full48_socs), 4) for x in full48_cum_events],
            "full48_ever_reused_societies": full48_cum_soc_ever,
        }
    return {
        "source": "research/v12_reuse_funnel_2026-11-11.json",
        "source_sha256": sha256_file(funnel_path),
        "arms": out,
    }


def extract_v16_trajectories() -> dict:
    v16 = json.loads((ROOT / "research/v16_results.json").read_text(encoding="utf-8"))
    n_blocks = len(v16["blocks"])
    hashes = []
    arms = {}
    for arm in ("N", "I"):
        total_by_p = [0] * 48
        alum_by_p = [0] * 48
        internal_by_p = [0] * 48
        first_p_per_block = []
        unique_reusers_cum_sum = [0] * 48

        for blk in v16["blocks"]:
            noms = set(blk["nominees"])
            ev_path = ROOT / blk["directory"] / arm / "events.jsonl"
            hashes.append({"seed": blk["seed"], "arm": arm, "path": str(ev_path.relative_to(ROOT)), "sha256": sha256_file(ev_path)})
            evs = [json.loads(line) for line in ev_path.read_text(encoding="utf-8").splitlines()]
            seen_reusers = set()
            first_p = None
            reusers_by_p = [set() for _ in range(48)]
            for e in evs:
                p = e["round"] - 1
                if not (1 <= p <= 48):
                    continue
                if e["kind"] == "service_result" and e.get("correct") and e.get("method") == "run_artifact":
                    a = e.get("actor")
                    others = [c for c in e.get("contributors", []) if c != a]
                    if others:
                        total_by_p[p - 1] += 1
                        if str(others[0]).startswith("mentor"):
                            alum_by_p[p - 1] += 1
                        else:
                            internal_by_p[p - 1] += 1
                        if first_p is None:
                            first_p = p
                        reusers_by_p[p - 1].add(a)
            first_p_per_block.append(first_p)
            for idx in range(48):
                seen_reusers |= reusers_by_p[idx]
                unique_reusers_cum_sum[idx] += len(seen_reusers)

        def cum(arr):
            s, out = 0, []
            for x in arr:
                s += x
                out.append(s)
            return out

        cum_tot = cum(total_by_p)
        cum_alum = cum(alum_by_p)
        cum_int = cum(internal_by_p)
        arms[arm] = {
            "blocks": n_blocks,
            "events_by_period": total_by_p,
            "cum_events_total": cum_tot,
            "cum_events_alumnus": cum_alum,
            "cum_events_internal": cum_int,
            "mean_cum_events_total": [round(x / n_blocks, 4) for x in cum_tot],
            "mean_cum_events_alumnus": [round(x / n_blocks, 4) for x in cum_alum],
            "mean_cum_events_internal": [round(x / n_blocks, 4) for x in cum_int],
            "mean_cum_unique_reusers": [round(x / n_blocks, 4) for x in unique_reusers_cum_sum],
            "ever_reused_societies_by_period": [
                sum(1 for fp in first_p_per_block if fp is not None and fp <= p) for p in range(1, 49)
            ],
            "share_events_after_p24": round((cum_tot[47] - cum_tot[23]) / cum_tot[47], 4) if cum_tot[47] else 0.0,
        }
    return {"blocks": n_blocks, "arms": arms, "log_hashes": hashes}


def extract_v20_trajectories() -> dict:
    v20 = json.loads((ROOT / "research/v20_results.json").read_text(encoding="utf-8"))
    n_blocks = len(v20["blocks"])
    hashes = []
    arms = {}
    for arm in ("N", "I"):
        total_by_p = [0] * 48
        alum_by_p = [0] * 48
        champ_by_p = [0] * 48
        other_int_by_p = [0] * 48
        first_p_any = []
        first_p_champ = []
        unique_reusers_cum_sum = [0] * 48

        for blk in v20["blocks"]:
            noms = set(blk["nominees"])
            ev_path = ROOT / blk["directory"] / arm / "events.jsonl"
            hashes.append({"seed": blk["seed"], "arm": arm, "path": str(ev_path.relative_to(ROOT)), "sha256": sha256_file(ev_path)})
            evs = [json.loads(line) for line in ev_path.read_text(encoding="utf-8").splitlines()]
            seen_reusers = set()
            fp_any, fp_ch = None, None
            reusers_by_p = [set() for _ in range(48)]
            for e in evs:
                p = e["round"] - 1
                if not (1 <= p <= 48):
                    continue
                if e["kind"] == "service_result" and e.get("correct") and e.get("method") == "run_artifact":
                    a = e.get("actor")
                    others = [c for c in e.get("contributors", []) if c != a]
                    if others:
                        total_by_p[p - 1] += 1
                        c0 = str(others[0])
                        if not A.is_internal(c0):
                            alum_by_p[p - 1] += 1
                        elif c0 in noms:
                            champ_by_p[p - 1] += 1
                            if fp_ch is None:
                                fp_ch = p
                        else:
                            other_int_by_p[p - 1] += 1
                        if fp_any is None:
                            fp_any = p
                        reusers_by_p[p - 1].add(a)
            first_p_any.append(fp_any)
            first_p_champ.append(fp_ch)
            for idx in range(48):
                seen_reusers |= reusers_by_p[idx]
                unique_reusers_cum_sum[idx] += len(seen_reusers)

        def cum(arr):
            s, out = 0, []
            for x in arr:
                s += x
                out.append(s)
            return out

        cum_tot = cum(total_by_p)
        cum_alum = cum(alum_by_p)
        cum_champ = cum(champ_by_p)
        cum_other = cum(other_int_by_p)
        cum_non_alum = [c + o for c, o in zip(cum_champ, cum_other)]
        arms[arm] = {
            "blocks": n_blocks,
            "events_by_period": total_by_p,
            "cum_events_total": cum_tot,
            "cum_events_alumnus": cum_alum,
            "cum_events_champion": cum_champ,
            "cum_events_other_internal": cum_other,
            "cum_events_non_alumnus": cum_non_alum,
            "mean_cum_events_total": [round(x / n_blocks, 4) for x in cum_tot],
            "mean_cum_events_alumnus": [round(x / n_blocks, 4) for x in cum_alum],
            "mean_cum_events_champion": [round(x / n_blocks, 4) for x in cum_champ],
            "mean_cum_events_non_alumnus": [round(x / n_blocks, 4) for x in cum_non_alum],
            "mean_cum_unique_reusers": [round(x / n_blocks, 4) for x in unique_reusers_cum_sum],
            "ever_reused_societies_any": [
                sum(1 for fp in first_p_any if fp is not None and fp <= p) for p in range(1, 49)
            ],
            "ever_reused_societies_champion_tool": [
                sum(1 for fp in first_p_champ if fp is not None and fp <= p) for p in range(1, 49)
            ],
            "share_events_after_p24": round((cum_tot[47] - cum_tot[23]) / cum_tot[47], 4) if cum_tot[47] else 0.0,
            "share_non_alumnus_after_p24": round((cum_non_alum[47] - cum_non_alum[23]) / cum_non_alum[47], 4) if cum_non_alum[47] else 0.0,
        }
    return {"blocks": n_blocks, "arms": arms, "log_hashes": hashes}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = {
        "kind": "post_hoc_not_prespecified",
        "as_of": "2026-12-01",
        "note": "Descriptive period-by-period cumulative verified cross-author Python reuse curves (N vs I) across Studies 1-3. Read-only, zero API calls, no hypothesis tests.",
        "v12_study1": extract_v12_trajectories(),
        "v16_study2": extract_v16_trajectories(),
        "v20_study3": extract_v20_trajectories(),
    }
    Path(args.output).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Print concise verification summary
    for study in ("v12_study1", "v16_study2", "v20_study3"):
        print("===", study, "===")
        for arm, d in out[study]["arms"].items():
            if study == "v12_study1":
                print(f"  {arm}: total_raw={d['raw_cum_events_by_period'][-1]} (p24={d['raw_cum_events_by_period'][23]}), NA_cum@24={d['nelson_aalen_cum_events_per_soc'][23]}, NA_cum@48={d['nelson_aalen_cum_events_per_soc'][47]}, KM@24={d['km_ever_reused_share'][23]}, KM@48={d['km_ever_reused_share'][47]}")
            elif study == "v16_study2":
                print(f"  {arm}: p8={d['cum_events_total'][7]}, p24={d['cum_events_total'][23]}, p48={d['cum_events_total'][47]} (mean {d['mean_cum_events_total'][47]}/soc; >p24 share={d['share_events_after_p24']}; alum={d['cum_events_alumnus'][47]}, int={d['cum_events_internal'][47]})")
            else:
                print(f"  {arm}: p8={d['cum_events_total'][7]}, p24={d['cum_events_total'][23]}, p48={d['cum_events_total'][47]} (mean {d['mean_cum_events_total'][47]}/soc; >p24={d['share_events_after_p24']}; alum={d['cum_events_alumnus'][47]}, champ={d['cum_events_champion'][47]}, other={d['cum_events_other_internal'][47]}; non-alum >p24={d['share_non_alumnus_after_p24']})")


if __name__ == "__main__":
    main()
