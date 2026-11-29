"""Offline worst-case observation size for v2.0 (plan section 7, item 1). No model/API call.

    /opt/homebrew/bin/python3 scripts/check_v20_observation_size.py --cap 90000

Every agent keeps the whole queue open, writes a near-maximum tool every period, and joins every
exchange with a full-length topic and four listed tools. The script reports the largest observation,
how often optional history had to be trimmed, and whether any observation failed to fit. Use it to
choose max_observation_chars in research/v20_freeze_inputs.json.
"""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_champ_mas.provider import canonical  # noqa: E402
from ai_champ_mas_v20.society import Society, ARMS, PLAN, EXCHANGE_TOPIC_CHARS  # noqa: E402


def empty(schema):
    kind = schema.get("type")
    if isinstance(kind, list):
        return None if "null" in kind else ""
    if kind == "string":
        return schema["enum"][0] if "enum" in schema else ""
    if kind == "boolean":
        return False
    if kind == "array":
        return []
    if kind == "object":
        return {k: empty(v) for k, v in schema["properties"].items()}
    return None


def action(**fields):
    step = empty(PLAN["properties"]["plan"]["items"])
    step.update(fields)
    plan = empty(PLAN)
    plan.update(plan=[step], request_followup=True, memory_note="n" * 500, brief_reason="r" * 400)
    return plan


class StressClient:
    is_live = False

    def __init__(self):
        self.calls, self.usage = 0, {"input_tokens": 0, "output_tokens": 0}
        self.largest, self.trimmed, self.counter = 0, 0, 0

    def complete(self, system, observation, schema, metadata):
        self.calls += 1
        self.largest = max(self.largest, len(canonical(observation)))
        self.trimmed += bool(observation["omitted_for_context"])
        ops, actor = observation["operations"], metadata["actor"]
        if "join_exchange" in ops and observation["resources"]["effort"] >= 2:
            own = [k for k in observation["known_artifact_ids"] if k.endswith("-" + actor)][-4:]
            return action(operation="join_exchange", content="t" * EXCHANGE_TOPIC_CHARS, artifact_ids=own)
        if observation["resources"]["effort"] >= 2:
            self.counter += 1
            # Distinct syntax trees, so every write creates a new tool rather than a duplicate.
            code = 'PAD = "%s"\n\ndef solve(payload):\n    return {"n": %d}\n' % ("x" * 9000, self.counter)
            return action(operation="write_artifact", artifact_kind="python", content=code, description="d" * 600)
        return action(operation="wait")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cap", type=int, required=True)
    parser.add_argument("--post-rounds", type=int, default=48)
    args = parser.parse_args()
    config = json.loads((ROOT / "configs/autonomy_v12_E_seed4101.json").read_text())
    config.update(environment="autonomous_v20", max_observation_chars=args.cap)
    client, report = StressClient(), {"cap": args.cap, "post_rounds": args.post_rounds, "arms": {}}
    world = Society(config)
    for _ in range(config["pre_rounds"]):
        world.step(client, "shared")
    for arm in ARMS:
        branch = deepcopy(world).branch_arm(arm)
        client.largest = client.trimmed = 0
        failure = None
        try:
            for _ in range(args.post_rounds):
                branch.step(client, arm)
        except RuntimeError as error:
            failure = str(error)
        report["arms"][arm] = {
            "largest_observation_chars": client.largest, "observations_with_trimmed_history": client.trimmed,
            "did_not_fit": failure, "periods_completed": branch.round - branch.post_start + 1,
            "open_jobs_end": sum(j["status"] == "open" for j in branch.jobs.values()),
            "artifacts": len(branch.artifacts),
            "exchange_events": sum(e["kind"] == "exchange_held" for e in branch.events),
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
