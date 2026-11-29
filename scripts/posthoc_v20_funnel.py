"""POST HOC, NOT PRESPECIFIED: where the diffusion of tools stalls in the v2.0 logs.

Written after the prespecified v2.0 analysis (research/v20_results.json) had been read. It makes no
model/API call, runs no test and changes no frozen file. Everything it reports is descriptive.

    /opt/homebrew/bin/python3 scripts/posthoc_v20_funnel.py --output research/v20_posthoc_funnel_2026-11-28.json

For every completed block and arm it follows each Python tool from creation to verified use by someone
else, by author class (champion = nominee, other internal, alumnus), and it tabulates how champions spent
their effort, including what the arm I workshop budget was spent on.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_v20 as A  # noqa: E402  (read-only helpers of the frozen analysis)

STAGES = ("created", "own_test_passed", "worked_for_author", "offered", "reached_someone", "prepared_by_other",
          "executed_by_other", "correct_use_by_other", "reused_in_2_periods", "revised_by_other")
EFFORT = {
    "direct_service": ("inspect", "submit", "submit_ai"),
    "run_tools": ("run_artifact", "run_workflow", "prepare_artifact", "request_sandbox"),
    "build_tools": ("write_artifact", "revise_artifact", "test_artifact", "test_workflow"),
    "funded_work": ("invest_work",),
    "learning": ("read_reference", "study_material", "ask_ai", "search", "search_memory", "retrieve", "read_case",
                 "read_work", "request_job_access"),
    "sharing": ("message", "publish", "share_reference", "share_job", "join_exchange", "contribute_demo",
                "respond_access_request", "discover_contact"),
    "scheduled_duty": ("scheduled_training", "scheduled_clinic", "scheduled_guest_duty"),
}
CATEGORY = {op: name for name, ops in EFFORT.items() for op in ops}


def actor_class(actor, nominees):
    if actor in nominees:
        return "champion"
    return "other_internal" if A.is_internal(actor) else "alumnus"


def arm_funnel(shared, events, nominees):
    nominees = set(nominees)
    owner, born = {}, {}
    flags = defaultdict(set)  # stage -> tool ids
    use_periods = defaultdict(set)  # tool -> post-periods with a correct use by someone else
    pairs = {}  # (tool, recipient) for champion tools sent by their author -> furthest stage
    reuse_matrix = Counter()
    effort, workshop, unused = Counter(), Counter(), 0
    champions = defaultdict(set)  # stage -> champions
    lecture_tools, forwarded_alumnus_tools = set(), 0
    channels = defaultdict(set)  # tool -> ways its author offered it
    for e in list(shared) + list(events):
        k, a = e["kind"], e.get("actor")
        p = e["round"] - A.POST_START + 1
        if k == "artifact_created" and e.get("kind_of_artifact") == "python":
            owner[e["artifact_id"]], born[e["artifact_id"]] = a, p
            flags["created"].add(e["artifact_id"])
        elif k == "artifact_revised":
            base = e.get("base_artifact")
            if base in owner and a != owner[base]:
                flags["revised_by_other"].add(base)
        elif k == "artifact_tested" and e.get("artifact_id") in owner:
            x = e["artifact_id"]
            if a == owner[x]:
                if e.get("results") and all(r.get("passed") for r in e["results"]):
                    flags["own_test_passed"].add(x)
            else:
                flags["executed_by_other"].add(x)
        elif k == "message_sent":
            for x in e.get("artifact_ids", []):
                if x in owner and a == owner[x]:
                    flags["offered"].add(x)
                    channels[x].add("message_attachment")
                    if a in nominees:
                        pairs.setdefault((x, e.get("target")), "sent")
                if x in owner and a in nominees and not A.is_internal(owner[x]):
                    forwarded_alumnus_tools += 1
        elif k == "artifact_published" and e.get("artifact_id") in owner and e.get("scope") != "private":
            flags["offered"].add(e["artifact_id"])
            channels[e["artifact_id"]].add("published")  # once per tool, however many scopes
        elif k == "exchange_joined":
            for x in e.get("artifact_ids", []):
                if x in owner:
                    flags["offered"].add(x)
                    channels[x].add("exchange_listing")
        elif k == "message_received":
            for x in e.get("artifact_ids", []):
                if x in owner and a != owner[x]:
                    flags["reached_someone"].add(x)
                    if e.get("message_kind") == "guest_lecture":
                        lecture_tools.add(x)
        elif k == "artifact_requested" and e.get("artifact_id") in owner and a != owner[e["artifact_id"]]:
            flags["reached_someone"].add(e["artifact_id"])
        elif k == "artifact_prepared" and e.get("artifact_id") in owner:
            x = e["artifact_id"]
            if a != owner[x]:
                flags["prepared_by_other"].add(x)
                if (x, a) in pairs:
                    pairs[(x, a)] = "prepared"
        elif k == "code_execution" and e.get("artifact_id") in owner and a != owner[e["artifact_id"]]:
            flags["executed_by_other"].add(e["artifact_id"])
        elif k == "service_result" and e.get("correct") and e.get("method") == "run_artifact":
            authors = {c for c in e.get("contributors", []) if c != a}
            for x in e.get("executed_artifacts", []):
                if x not in owner:
                    continue
                if owner[x] == a:
                    flags["worked_for_author"].add(x)
                else:
                    flags["correct_use_by_other"].add(x)
                    use_periods[x].add(p)
                    if (x, a) in pairs:
                        pairs[(x, a)] = "correct_use"
            for c in authors:
                reuse_matrix[(actor_class(c, nominees), actor_class(a, nominees))] += 1
        if not 1 <= p <= A.POST_PERIODS:
            continue
        if k == "effort_spent" and a in nominees:
            effort[CATEGORY.get(e.get("operation"), "other")] += e.get("units", 0)
        elif k == "workshop_effort_spent":
            workshop[e["operation"]] += e["units"]
        elif k == "period_budget_closed" and a in nominees:
            unused += e.get("remaining", 0)
    flags["reused_in_2_periods"] = {x for x, periods in use_periods.items() if len(periods) >= 2}
    by_class = {name: {stage: 0 for stage in STAGES} for name in ("champion", "other_internal", "alumnus")}
    for stage in STAGES:
        for x in flags[stage]:
            by_class[actor_class(owner[x], nominees)][stage] += 1
    for stage in ("created", "worked_for_author", "offered", "prepared_by_other", "correct_use_by_other"):
        champions[stage] = {owner[x] for x in flags[stage] if owner[x] in nominees}
    pair_stage = Counter(pairs.values())
    offer = {"exchange_listing": 0, "published": 0, "message_attachment": 0, "never_attached_to_message": 0}
    combinations = Counter()
    for x, used in channels.items():
        if owner[x] not in nominees:
            continue
        for name in used:
            offer[name] += 1
        offer["never_attached_to_message"] += "message_attachment" not in used
        combinations["+".join(sorted(used))] += 1
    return {
        "tools_by_author_class": by_class,
        "champions_reaching": {stage: len(who) for stage, who in champions.items()},
        "champion_tools_offered_by_channel": {**offer, "combinations": dict(sorted(combinations.items()))},
        "champion_tool_recipient_pairs": {
            "sent_by_author": len(pairs),
            "prepared_by_recipient": pair_stage["prepared"] + pair_stage["correct_use"],
            "correct_use_by_recipient": pair_stage["correct_use"]},
        "reuse_events_author_to_user": {f"{a}->{b}": n for (a, b), n in sorted(reuse_matrix.items())},
        "champion_effort_units": dict(effort),
        "champion_unused_effort_units": unused,
        "workshop_units_by_operation": dict(workshop),
        "alumnus_tools_delivered_by_guest_lecture": len(lecture_tools),
        "alumnus_tool_attachments_sent_on_by_champions": forwarded_alumnus_tools,
    }


def add(total, part):
    for key, value in part.items():
        if isinstance(value, dict):
            add(total.setdefault(key, {}), value)
        else:
            total[key] = total.get(key, 0) + value
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    results = json.loads((ROOT / "research/v20_results.json").read_text())
    totals, blocks = {arm: {} for arm in A.ARMS}, []
    for block in results["blocks"]:
        folder = ROOT / block["directory"]
        read = lambda name: [json.loads(line) for line in (folder / name / "events.jsonl").read_text().splitlines()]  # noqa: E731
        shared = read("shared")
        row = {"seed": block["seed"]}
        for arm in A.ARMS:
            row[arm] = arm_funnel(shared, read(arm), block["nominees"])
            add(totals[arm], json.loads(json.dumps(row[arm])))
        blocks.append(row)
    out = {
        "kind": "post_hoc_not_prespecified",
        "note": "Descriptive only. Written and run after the prespecified v2.0 results were known. No test, no API call.",
        "blocks": len(blocks), "champions_per_arm": 3 * len(blocks),
        "revision_note": ("champion_tools_offered_by_channel was added on 2026-11-28 during manuscript review. It counts "
                          "distinct champion tools per channel; a tool published at two scopes counts once. No other "
                          "field changed."),
        "stage_definitions": {
            "created": "Python tool created (any period)",
            "own_test_passed": "the author ran a test batch in which every case passed",
            "worked_for_author": "the author completed a real request correctly with it",
            "offered": "the author attached it to a message, published it beyond private scope, or listed it at an exchange",
            "reached_someone": "someone else received it in a message or requested it from a catalogue",
            "prepared_by_other": "someone else prepared it for execution",
            "executed_by_other": "someone else tested or ran it",
            "correct_use_by_other": "someone else completed a real request correctly with it",
            "reused_in_2_periods": "correct use by others in at least two post-periods",
            "revised_by_other": "someone else made a revised version of it (not counted as reuse by the frozen analysis)"},
        "totals_by_arm": totals, "per_block": blocks,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
