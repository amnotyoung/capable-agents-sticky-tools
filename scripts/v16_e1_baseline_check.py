"""Post-hoc E1 baseline recount from v0.16 logs and power simulation for the deferred v0.17 design.

Not prespecified. No API calls. Reads runs/autonomy-v16-seed*/ through scripts/analyze_v16.py helpers.

E1 (v0.17 draft, section 6): non-champion internal actors (org*, not a nominee) with a verified
cross-author run_artifact completion of a tool that a champion authored (contributors include a
nominee) or delivered (the actor had earlier received the executed artifact in a message from a
nominee). Counted over post-periods 1-48.

Power: exact two-sided sign-flip test on paired H - I16 differences. I16 block values are drawn from
the pooled v0.16 E1 levels (N and I); H adds Poisson(lambda) champion-routed reusers, capped at 9.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import analyze_v16 as A  # noqa: E402

OUT = ROOT / "research/v16_e1_baseline_2026-11-26.json"


def e1_counts(events, nominees):
    received = {}
    e1, made, carried = set(), set(), set()
    for e in events:
        p = e["round"] - A.POST_START + 1
        if e["kind"] == "message_received" and e.get("sender") in nominees:
            received.setdefault(e["actor"], set()).update(e.get("artifact_ids", []))
        if not (1 <= p <= 48):
            continue
        if e["kind"] != "service_result" or not e.get("correct") or e.get("method") != "run_artifact":
            continue
        a = e["actor"]
        if not str(a).startswith("org") or a in nominees:
            continue
        contributors = set(e.get("contributors", []))
        if not any(c != a for c in contributors):
            continue
        by_made = bool(contributors & nominees)
        by_carry = bool(set(e.get("executed_artifacts", [])) & received.get(a, set()))
        if by_made or by_carry:
            e1.add(a)
            (made if by_made else carried).add(a)
    return {"e1": len(e1), "authored": len(made), "delivered_only": len(carried)}


def signflip_p(d):
    dist = {0: 1}
    for x in np.abs(d).astype(int):
        nxt = {}
        for s, c in dist.items():
            nxt[s + x] = nxt.get(s + x, 0) + c
            nxt[s - x] = nxt.get(s - x, 0) + c
        dist = nxt
    obs = abs(int(d.sum()))
    return sum(c for s, c in dist.items() if abs(s) >= obs) / 2 ** len(d)


def power(base, n, lam, rng, sims=4000):
    hits = 0
    for _ in range(sims):
        i16 = rng.choice(base, size=n)
        h = np.minimum(rng.choice(base, size=n) + rng.poisson(lam, size=n), 9)
        hits += signflip_p(h - i16) <= 0.05
    return round(hits / sims, 3)


def main():
    blocks = []
    for seed in A.SEEDS:
        folder = A.resolve_block_folder(seed)
        manifest = json.loads((folder / "manifest.json").read_text())
        if manifest.get("status") != "completed":
            blocks.append({"seed": seed, "status": manifest.get("status")})
            continue
        nominees = set(manifest["nominees"])
        row = {"seed": seed, "status": "completed"}
        for arm in A.ARMS:
            events = [json.loads(x) for x in (folder / arm / "events.jsonl").read_text().splitlines()]
            row[arm] = e1_counts(events, nominees)
        blocks.append(row)
    done = [b for b in blocks if b["status"] == "completed"]
    base = np.array([b[arm]["e1"] for b in done for arm in A.ARMS])
    rng = np.random.default_rng(26)
    grid = {str(n): {str(lam): power(base, n, lam, rng) for lam in (0.5, 0.75, 1.0, 1.5, 2.0)}
            for n in (8, 12, 16, 20)}
    out = {
        "kind": "post_hoc_not_prespecified",
        "new_model_api_calls": 0,
        "definition": __doc__.strip().split("\n\n")[1],
        "blocks": blocks,
        "totals": {arm: sum(b[arm]["e1"] for b in done) for arm in A.ARMS},
        "power_model": __doc__.strip().split("\n\n")[2],
        "power_by_blocks_and_lambda": grid,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"totals": out["totals"], "power": grid}, indent=1))


if __name__ == "__main__":
    main()
