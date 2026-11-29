"""Execution checks for completed v2.0 blocks, and nothing else. No model/API call.

    /opt/homebrew/bin/python3 scripts/check_v20_execution.py --first-stage
    /opt/homebrew/bin/python3 scripts/check_v20_execution.py

This is the only report that may be read between the first stage and the rest of the matrix. It shows
whether the arm I treatment was delivered and used (workshop effort, exchange participation), whether
the alumni queues ran, and host or transport faults. It prints no reuse, diffusion or completion
outcome of the focal organizations: those are read once, by scripts/analyze_v20.py, after the run.
"""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_v20 as A  # noqa: E402

# The only per-arm fields this report may show.
EXECUTION_FIELDS = (
    "workshop_units_granted", "workshop_units_spent", "workshop_use_rate", "exchange_events",
    "external_arrivals", "completed_external_1_48", "open_backlog_external_end", "execution_timeouts",
)


def report(root, seeds, thresholds, post_periods=A.POST_PERIODS):
    blocks, pending = [], []
    for seed in seeds:
        block, status = A.load_block(seed, root, post_periods)
        if block is None:
            pending.append({"seed": seed, "status": status})
        else:
            blocks.append(block)
    result = {"kind": "v20_execution_checks_only", "blocks_completed": len(blocks), "not_completed": pending}
    if not blocks:
        return result
    result["pooled"] = A.execution_checks(blocks, thresholds)
    result["blocks"] = [
        {"seed": b["seed"], "strict_replay_passed": b["strict_replay_passed"],
         **{arm: {k: b[arm][k] for k in EXECUTION_FIELDS} for arm in A.ARMS}}
        for b in blocks
    ]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--first-stage", action="store_true", help="Only the blocks of the first stage")
    args = parser.parse_args()
    protocol = A.find_protocol(ROOT)
    seeds = protocol["inputs"]["matrix_seeds"]
    if args.first_stage:
        seeds = seeds[:protocol["inputs"]["staged_first_blocks"]]
    thresholds = {k: protocol["inputs"]["manipulation_thresholds"][k]
                  for k in ("workshop_use_rate_min", "exchange_participation_min")}
    out = report(ROOT, seeds, thresholds)
    out["staged_review_rule"] = protocol["inputs"].get("staged_review_rule")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
