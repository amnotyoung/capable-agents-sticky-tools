"""Write the v2.0 configurations and the freeze record. No model/API call. Refuses to overwrite.

    /opt/homebrew/bin/python3 scripts/freeze_v20.py --status    # list what is still undecided
    /opt/homebrew/bin/python3 scripts/freeze_v20.py --freeze    # write configs and the frozen protocol

The freeze refuses to run while research/v20_freeze_inputs.json has an undecided value or the wording
in ai_champ_mas_v20/texts.py is not approved at its current hash.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_champ_mas.provider import digest, save_json  # noqa: E402
from ai_champ_mas_v20.runner import (  # noqa: E402
    BLOCKS, INPUTS, VERSION, expected_config, load_inputs, missing_inputs, source_files, texts_hash, validate_config,
)
import analyze_v20  # noqa: E402

PLAN = "research/v20_self_built_champion_design_draft_2026-11-26.md"
SCRIPTS = ["scripts/run_v20_matrix.py", "scripts/analyze_v20.py", "scripts/freeze_v20.py",
           "scripts/check_v20_observation_size.py", "scripts/check_v20_parallel_sandbox.py",
           "scripts/check_v20_execution.py", "scripts/run_v12_matrix.py"]


def freeze_path():
    return ROOT / f"research/v20_frozen_protocol_{datetime.now(timezone.utc).date().isoformat()}.json"


def existing_freeze():
    return sorted((ROOT / "research").glob("v20_frozen_protocol_*.json"))


def status():
    inputs = load_inputs()
    return {"texts_hash": texts_hash(), "undecided": missing_inputs(inputs),
            "existing_freeze": [str(p.relative_to(ROOT)) for p in existing_freeze()]}


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.status:
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return
    if existing_freeze():
        raise SystemExit("Freeze exists; never overwrite")
    inputs = load_inputs()
    undecided = missing_inputs(inputs)
    if undecided:
        raise SystemExit("Cannot freeze. Undecided: " + "; ".join(undecided))
    configs = [validate_config(expected_config(s, inputs), inputs) for s in inputs["matrix_seeds"]]
    smoke = validate_config(expected_config(inputs["smoke_seed"], inputs, smoke=True), inputs)
    for c in configs + [smoke]:
        path = ROOT / f"configs/autonomy_v20_seed{c['seed']}.json"
        if path.exists():
            raise SystemExit("Config exists: " + str(path))
    for c in configs + [smoke]:
        save_json(ROOT / f"configs/autonomy_v20_seed{c['seed']}.json", c)
    save_json(freeze_path(), {
        "version": VERSION,
        "status": "frozen_before_smoke_and_matrix",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "plan": PLAN,
        "plan_hash": digest((ROOT / PLAN).read_text()),
        "inputs": inputs,
        "inputs_file_hash": digest(INPUTS.read_text()),
        "texts_hash": texts_hash(),
        "paid_calls_before_freeze": {
            "record": "research/v20_flex_probe_2026-11-26.json",
            "note": "Three mechanical Flex-tier probe calls. No smoke or matrix call precedes this freeze.",
        },
        "service_tier": {
            "tier": "flex",
            "pricing_reference": "https://developers.openai.com/api/docs/pricing",
            "checked_on": "2026-11-26",
            "fallback": "None. If Flex is unavailable the run stops and the principal investigator decides.",
        },
        "post_smoke_rule": (
            "After the smoke block only mechanical defects may be fixed, each disclosed. Behavioural numbers "
            "of the smoke block (reuse, exchange participation, workshop use) cannot change the design, "
            "wording, metrics, tests or block count."),
        "hard_stop": "One matrix run. Whatever the result, no further simulation run precedes the manuscript.",
        "arms": {"N": "World v2.0 only", "I": "World v2.0 plus C1 workshop budget, C2 hub-leader role and label, "
                                              "C3 exchange events and the inherited cohort, alumnus and sandbox package (plan: I_v2)"},
        "prespecified_analysis": {
            "script": "scripts/analyze_v20.py",
            "primary_P1": "Paired I - N difference in E1_self over post-periods 1-48, exact two-sided sign-flip test, alpha = 0.05.",
            "secondary_Holm": ["S1 E1_hub", "S2 non-nominee staff reusers", "S3 cross-organization reuse events",
                               "S4 focal completions in post-periods 9-48"],
            "readings": analyze_v20.PRESPECIFIED_READINGS,
            "uptake_note": analyze_v20.UPTAKE_NOTE.strip(),
            "inclusion": "Blocks whose two arms both completed 48 post-periods. Others are listed, never imputed or replaced.",
            "non_rejection": "Reported as inconclusive, not as evidence of no effect.",
        },
        "source_hashes": {str(p.relative_to(ROOT)): digest(p.read_text()) for p in source_files()},
        "script_hashes": {p: digest((ROOT / p).read_text()) for p in SCRIPTS},
        "configurations": configs,
        "smoke_configuration": smoke,
        "blocks": BLOCKS,
        "budget_usd": inputs["budget_cap_usd"],
        "parallel_blocks": inputs["parallel_blocks"],
        "staged_first_blocks": inputs["staged_first_blocks"],
        "maximum_attempts": configs[0]["max_calls"] * len(configs) + smoke["max_calls"],
        "retry_policy": ("Identical request only: at most two transport retries and one syntax retry per logical "
                         "request, four attempts in all. Unbilled Flex capacity 429s are retried with backoff "
                         "outside that limit and excluded from the ledger and the call cap."),
    })
    print("Frozen:", freeze_path().relative_to(ROOT))


if __name__ == "__main__":
    main()
