"""Unit tests for the v2.0 world and the N / I arms. No model/API call."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_champ_mas.provider import canonical, digest  # noqa: E402
from ai_champ_mas_v20 import runner, texts  # noqa: E402
from ai_champ_mas_v20.society import (  # noqa: E402
    Society, ARMS, PLAN, EXCHANGE_FEE, EXCHANGE_OFFSETS, EXCHANGE_TOPIC_CHARS, WORKSHOP_UNITS,
)

INPUTS = {
    "matrix_seeds": list(range(9001, 9021)), "smoke_seed": 9000, "smoke_post_rounds": 10,
    "budget_cap_usd": 1.0, "parallel_blocks": 2, "flex_timeout_seconds": 600, "flex_429_max_retries": 3,
    "flex_429_backoff_seconds": [0, 0], "max_observation_chars": 90000, "staged_first_blocks": 0,
    "manipulation_thresholds": {"workshop_use_rate_min": 0.5,
                                "exchange_participation_min": {"champions": 0.5, "alumni": 0.5, "others": 0.2}},
    "text_neutrality_review": {"approved": True, "reviewers": ["test"], "date": "2026-11-26",
                               "texts_hash": runner.texts_hash()},
}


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


def plan(followup=True, **fields):
    step = empty(PLAN["properties"]["plan"]["items"])
    step.update(fields)
    value = empty(PLAN)
    value.update(plan=[step], request_followup=followup)
    return value


WAIT = plan(followup=False, operation="wait")


class ScriptClient:
    """Returns the scripted plan for (actor, phase) in the current step, otherwise waits."""
    is_live = False

    def __init__(self, script=None):
        self.script, self.calls, self.usage = script or {}, 0, {"input_tokens": 0, "output_tokens": 0}
        self.seen = {}

    def complete(self, system, observation, schema, metadata):
        self.calls += 1
        self.seen[(metadata["actor"], metadata["phase"])] = observation
        choice = self.script.get((metadata["actor"], metadata["phase"]))
        if callable(choice):
            choice = choice(observation)
        return deepcopy(choice or WAIT)


class RecordingClient(ScriptClient):
    def __init__(self):
        super().__init__()
        self.records = []

    def complete(self, system, observation, schema, metadata):
        value = super().complete(system, observation, schema, metadata)
        self.records.append({"record_type": "result", "metadata": metadata, "parsed": value,
                             "request": {"input": [{"role": "system", "content": system},
                                                   {"role": "user", "content": canonical(observation)}],
                                         "text": {"format": {"schema": schema}}}})
        return value


def config(seed=9001, **changes):
    return {**runner.expected_config(seed, INPUTS), **changes}


def shared_world(seed=9001):
    world = Society(config(seed))
    for _ in range(2):
        world.step(ScriptClient(), "shared")
    return world


def branched(arm, seed=9001):
    return shared_world(seed).branch_arm(arm)


def last(world, kind, actor=None):
    return [e for e in world.events if e["kind"] == kind and (actor is None or e["actor"] == actor)]


class WorkloadTests(unittest.TestCase):
    def test_arrivals_match_the_plan_and_series_stay_unique(self):
        world = shared_world()
        pre = [j for j in world.jobs.values() if j["created"] >= 0]
        self.assertEqual({o: sum(j["org"] == o for j in pre) for o in world.organizations},
                         {"org0": 4, "org1": 4, "org2": 4, "external0": 1, "external1": 1})
        arm = world.branch_arm("N")
        for _ in range(48):
            arm.step(ScriptClient(), "N")
        post = [j for j in arm.jobs.values() if j["created"] >= arm.post_start]
        counts = {o: sum(j["org"] == o for j in post) for o in arm.organizations}
        self.assertEqual(counts, {"org0": 216, "org1": 216, "org2": 216, "external0": 54, "external1": 54})
        by_period = [sum(j["org"] == "org0" and j["created"] == arm.post_start + k for j in post) for k in range(4)]
        self.assertEqual(by_period, [4, 5, 4, 5])
        external = [sum(j["org"] == "external0" and j["created"] == arm.post_start + k for j in post) for k in range(8)]
        self.assertEqual(external, [1, 1, 1, 1, 1, 1, 1, 2])
        keys = [(j["series_id"], j["series_revision"]) for j in arm.jobs.values()]
        self.assertEqual(len(keys), len(set(keys)))

    def test_both_arms_branch_from_one_identical_world(self):
        world = shared_world()
        n, i = world.branch_arm("N").snapshot(), world.branch_arm("I").snapshot()
        self.assertEqual(n.pop("components"), [])
        self.assertIn("training", i.pop("components"))
        self.assertEqual((n.pop("arm_label"), i.pop("arm_label")), ARMS)
        self.assertEqual(digest(n), digest(i))
        with self.assertRaises(ValueError):
            world.branch_arm("I").branch_arm("N")

    def test_the_same_prompt_and_schema_reach_both_arms(self):
        world = shared_world()
        self.assertEqual(world.branch_arm("N").prompt(), world.branch_arm("I").prompt())
        self.assertTrue(world.prompt().endswith(texts.PROMPT_ADDENDUM))
        self.assertIn("join_exchange", PLAN["properties"]["plan"]["items"]["properties"]["operation"]["enum"])


class AlumniAuthorityTests(unittest.TestCase):
    def test_an_alumnus_completes_own_work_and_cannot_complete_internal_work(self):
        world = Society(config())
        world.begin_round()
        own = "job-external0-000"
        obs = world.observe("mentor-0")
        self.assertIn(own, [j["id"] for j in obs["organization_queue"]])
        for name in ("inspect", "submit", "claim_job"):
            self.assertIn(name, obs["operations"])
        self.assertNotIn("run_artifact", obs["operations"])  # as for anyone who knows no Python tool yet
        self.assertNotIn("share_job", obs["operations"])
        self.assertEqual(obs["mission"], texts.MENTOR_MISSION)
        self.assertTrue(all(row["org"].startswith("org") for row in obs["public_problem_directory"]))
        self.assertTrue(all(row["org"].startswith("org") for row in world.observe("org0-s0")["public_problem_directory"]))

        world.phase = 0
        world.apply_plan("mentor-0", plan(operation="inspect", target=own), obs, None, "shared")
        answer = json.dumps({"answers": world.jobs[own]["expected"]})
        world.apply_plan("mentor-0", plan(operation="submit", target=own, content=answer), world.observe("mentor-0"), None, "shared")
        self.assertEqual(world.jobs[own]["status"], "completed")
        self.assertEqual(world.agents["mentor-0"]["effort"], 0)

        world.apply_plan("mentor-1", plan(operation="write_artifact", artifact_kind="python",
                                          content="def solve(payload):\n    return {}\n", description="own tool"),
                         world.observe("mentor-1"), None, "shared")
        self.assertIn("run_artifact", world.observe("mentor-1")["operations"])

        # Read access to an internal case never becomes submission authority.
        internal = next(j for j in world.jobs.values() if j["org"] == "org0" and j["status"] == "open")
        internal["readers"].append("mentor-1")
        world.agents["mentor-1"]["known_jobs"].append(internal["id"])
        answer = json.dumps({"answers": internal["expected"]})
        world.apply_plan("mentor-1", plan(operation="submit", target=internal["id"], content=answer),
                         world.observe("mentor-1"), None, "shared")
        self.assertEqual(internal["status"], "open")
        rejected = last(world, "action_result", "mentor-1")[-1]
        self.assertFalse(rejected["accepted"])
        self.assertIn("own organization", rejected["reason"])
        self.assertEqual(world.agents["mentor-1"]["effort"], 2)  # only the tool was paid for
        jobs = {j["id"]: j for j in world.observe("mentor-1")["readiness"]["jobs"]}
        self.assertFalse(jobs[internal["id"]]["submission_role_allowed"])


class WorkshopBudgetTests(unittest.TestCase):
    def setUp(self):
        self.world = branched("I")
        self.world.begin_round()  # post-period 1 is the first course period
        self.world.phase = 0
        self.a, self.b, self.c = self.world.nominees

    def act(self, aid, **fields):
        self.world.apply_plan(aid, plan(**fields), self.world.observe(aid), None, "I")
        return last(self.world, "action_result", aid)[-1]

    def own_job(self, aid):
        org = self.world.agents[aid]["org"]
        return next(j["id"] for j in self.world.jobs.values() if j["org"] == org and j["status"] == "open")

    def test_course_time_becomes_workshop_effort_without_adding_capacity(self):
        for aid in self.world.nominees:
            a = self.world.agents[aid]
            self.assertEqual((a["effort"], a["workshop_effort"]), (4, WORKSHOP_UNITS))
            resources = self.world.observe(aid)["resources"]
            self.assertEqual((resources["effort"], resources["workshop_effort"], resources["general_effort"]), (4, 2, 2))
            self.assertEqual(resources["workshop_note"], texts.WORKSHOP_NOTE)
        other = next(x for x in self.world.focal_agents if x not in self.world.nominees)
        self.assertEqual(self.world.agents[other]["workshop_effort"], 0)
        self.assertNotIn("workshop_effort", self.world.observe(other)["resources"])
        self.assertEqual(len(last(self.world, "workshop_effort_granted")), 3)
        deducted = [e for e in last(self.world, "effort_spent") if e["operation"] == "scheduled_training"]
        self.assertEqual(sum(e["units"] for e in deducted), 6)

    def test_workshop_effort_is_spent_first_and_spills_into_general_effort(self):
        self.assertTrue(self.act(self.a, operation="inspect", target=self.own_job(self.a))["accepted"])
        agent = self.world.agents[self.a]
        self.assertEqual((agent["effort"], agent["workshop_effort"]), (3, 1))
        result = self.act(self.a, operation="write_artifact", artifact_kind="python",
                          content="def solve(payload):\n    return {}\n", description="register helper")
        self.assertTrue(result["accepted"])
        agent = self.world.agents[self.a]
        self.assertEqual((agent["effort"], agent["workshop_effort"]), (1, 0))
        spent = last(self.world, "workshop_effort_spent", self.a)
        self.assertEqual([(e["operation"], e["units"], e["general_units"]) for e in spent],
                         [("inspect", 1, 0), ("write_artifact", 1, 1)])

    def test_blocked_actions_see_general_effort_only(self):
        job = self.own_job(self.b)
        self.act(self.b, operation="inspect", target=job)
        answer = json.dumps({"answers": self.world.jobs[job]["expected"]})
        rejected = self.act(self.b, operation="submit", target=job, content=answer)
        self.assertFalse(rejected["accepted"])
        self.assertIn("effort unavailable", rejected["reason"])
        agent = self.world.agents[self.b]
        self.assertEqual((agent["effort"], agent["workshop_effort"]), (3, 1))
        self.assertEqual(self.world.jobs[job]["status"], "open")
        rows = {r["operation"]: r for r in self.world.observe(self.b)["readiness"]["operations"]}
        self.assertEqual((rows["submit"]["remaining_effort"], rows["submit"]["cost_affordable_now"]), (2, False))
        self.assertEqual((rows["write_artifact"]["remaining_effort"], rows["write_artifact"]["cost_affordable_now"]), (3, True))

    def test_sharing_uses_general_effort_and_leaves_workshop_effort_untouched(self):
        contact = self.world.agents[self.c]["contacts"][0]
        self.assertTrue(self.act(self.c, operation="message", target=contact, content="note")["accepted"])
        agent = self.world.agents[self.c]
        self.assertEqual((agent["effort"], agent["workshop_effort"]), (3, 2))
        self.assertEqual(last(self.world, "workshop_effort_spent", self.c), [])

    def test_only_own_organization_cases_are_workshop_eligible(self):
        other = next(j for j in self.world.jobs.values() if j["org"] != self.world.agents[self.a]["org"]
                     and j["org"].startswith("org") and j["status"] == "open")
        st = {"operation": "inspect", "target": other["id"]}
        self.assertFalse(self.world.workshop_eligible(self.a, st))
        self.assertTrue(self.world.workshop_eligible(self.a, {"operation": "inspect", "target": self.own_job(self.a)}))
        for name in ("submit", "submit_ai", "run_artifact", "run_workflow", "message", "publish", "share_reference",
                     "contribute_demo", "discover_contact", "request_job_access", "read_case", "join_exchange"):
            self.assertFalse(self.world.workshop_eligible(self.a, {"operation": name, "target": None}), name)
        self.assertTrue(self.world.workshop_eligible(
            self.a, {"operation": "invest_work", "target": None, "work_id": None, "draft_operation": "write_artifact"}))
        self.assertFalse(self.world.workshop_eligible(
            self.a, {"operation": "invest_work", "target": self.own_job(self.a), "work_id": None, "draft_operation": "submit"}))

    def test_workshop_effort_expires_and_exists_only_in_course_periods_of_arm_I(self):
        self.world.end_round()
        self.world.begin_round()  # post-period 2 has no course session
        for aid in self.world.nominees:
            self.assertEqual((self.world.agents[aid]["effort"], self.world.agents[aid]["workshop_effort"]), (4, 0))
            self.assertNotIn("workshop_effort", self.world.observe(aid)["resources"])
        world = branched("I")
        for _ in range(12):
            world.step(ScriptClient(), "I")
        periods = sorted({e["round"] - world.post_start + 1 for e in last(world, "workshop_effort_granted")})
        self.assertEqual(periods, [1, 3, 5, 7, 8])
        control = branched("N")
        for _ in range(8):
            control.step(ScriptClient(), "N")
        self.assertEqual(last(control, "workshop_effort_granted"), [])
        self.assertTrue(all(a["workshop_effort"] == 0 for a in control.agents.values()))


class HubRoleTests(unittest.TestCase):
    def test_role_text_and_label_appear_only_in_arm_I_after_the_branch(self):
        world = shared_world()
        nominee = world.nominees[0]
        colleague = next(x for x in world.focal_agents if world.agents[x]["org"] == world.agents[nominee]["org"]
                         and x not in world.nominees)
        world.begin_round()
        self.assertNotIn("program_role", world.observe(nominee))
        for arm, expected in (("I", True), ("N", False)):
            branch = branched(arm)
            branch.begin_round()
            obs = branch.observe(nominee)
            self.assertEqual(obs.get("program_role") == texts.HUB_ROLE_TEXT, expected)
            self.assertEqual(obs["profile"].get("designation") == texts.HUB_LABEL, expected)
            entry = next(c for c in branch.observe(colleague)["contacts"] if c["id"] == nominee)
            self.assertEqual(entry.get("designation") == texts.HUB_LABEL, expected)
            self.assertEqual("exchange" in obs, expected)


class ExchangeTests(unittest.TestCase):
    def reach_first_exchange(self, arm="I"):
        world = branched(arm)
        for _ in range(EXCHANGE_OFFSETS[0]):
            world.step(ScriptClient(), arm)
        return world

    def test_any_agent_may_join_with_a_topic_and_contacts_follow(self):
        world = self.reach_first_exchange()
        champion, manager = world.nominees[0], "org1-m"
        silent = next(x for x in world.focal_agents if x not in world.nominees and not x.endswith("-m"))
        script = {
            (champion, 0): plan(operation="join_exchange", content="How we check the register"),
            ("mentor-0", 0): plan(operation="join_exchange", content="x" * (EXCHANGE_TOPIC_CHARS + 50)),
            (manager, 0): plan(operation="join_exchange", content="Where do references change?"),
            (silent, 0): plan(operation="join_exchange", content="   "),
        }
        client = ScriptClient(script)
        world.step(client, "I")
        for aid in world.agents:
            self.assertIn("join_exchange", client.seen[(aid, 0)]["operations"])
            self.assertTrue(client.seen[(aid, 0)]["exchange"]["open_this_period"])
        record = world.exchange_log[-1]
        self.assertEqual(sorted(record["participants"]), sorted([champion, "mentor-0", manager]))
        self.assertEqual(record["post_period"], 9)
        self.assertEqual(max(len(t["topic"]) for t in record["topics"]), EXCHANGE_TOPIC_CHARS)
        attempt = next(e for e in last(world, "action_result", silent) if e["operation"] == "join_exchange")
        self.assertFalse(attempt["accepted"])
        self.assertIn("listening-only", attempt["reason"])
        fees = [e for e in last(world, "effort_spent") if e["operation"] == "join_exchange"]
        self.assertEqual([e["units"] for e in fees], [EXCHANGE_FEE] * 3)

        world.begin_round()
        self.assertIn("mentor-0", world.agents[champion]["contacts"])
        self.assertIn(manager, world.agents["mentor-0"]["contacts"])
        self.assertNotIn("join_exchange", world.observe(champion)["operations"])
        self.assertEqual(world.observe(champion)["exchange"]["last_event"]["participants"], record["participants"])
        outsider = world.observe(silent)["exchange"]["last_event"]
        self.assertEqual(outsider, {"period": record["period"], "held": True, "you_participated": False})
        self.assertEqual(world.observe(champion)["exchange"]["next_period"], world.post_start + EXCHANGE_OFFSETS[1])

    def test_listed_tools_are_described_but_not_transferred(self):
        world = self.reach_first_exchange()
        owner, listener = "org0-s0", "org2-m"
        world.begin_round()
        world.phase = 0
        world.apply_plan(owner, plan(operation="write_artifact", artifact_kind="python",
                                     content="def solve(payload):\n    return {}\n", description="d" * 400),
                         world.observe(owner), None, "I")
        key = world.agents[owner]["known_artifacts"][-1]
        world.apply_plan(owner, plan(operation="join_exchange", content="a tool", artifact_ids=[key]),
                         world.observe(owner), None, "I")
        world.apply_plan(listener, plan(operation="join_exchange", content="a question"), world.observe(listener), None, "I")
        foreign = plan(operation="join_exchange", content="not mine", artifact_ids=[key])
        world.apply_plan("org1-s0", foreign, world.observe("org1-s0"), None, "I")
        self.assertFalse(last(world, "action_result", "org1-s0")[-1]["accepted"])
        world.end_round()
        world.begin_round()
        listed = world.observe(listener)["exchange"]["last_event"]["topics"][0]["tools"][0]
        self.assertEqual((listed["id"], len(listed["description"])), (key, 200))
        self.assertNotIn("content", listed)
        self.assertNotIn(key, world.agents[listener]["known_artifacts"])

    def test_five_events_in_arm_I_and_none_in_arm_N(self):
        world = branched("I")
        for _ in range(48):
            world.step(ScriptClient(), "I")
        self.assertEqual([e["post_period"] for e in last(world, "exchange_held")], [9, 17, 25, 33, 41])
        self.assertEqual(len(world.exchange_log), 5)
        control = self.reach_first_exchange("N")
        control.begin_round()
        obs = control.observe(control.nominees[0])
        self.assertNotIn("exchange", obs)
        self.assertNotIn("join_exchange", obs["operations"])


class ObservationAndReplayTests(unittest.TestCase):
    def test_optional_history_is_trimmed_before_the_run_would_stop(self):
        world = branched("I")
        for _ in range(3):
            world.step(ScriptClient(), "I")
        world.begin_round()
        aid = world.nominees[0]
        full = world.observe(aid)
        self.assertEqual(full["omitted_for_context"], [])
        optional = sum(len(canonical(full[k])) for k in ("recent_outcomes", "knowledge_sources"))
        world.config = {**world.config, "max_observation_chars": len(canonical(full)) - optional // 2}
        trimmed = world.observe(aid)
        self.assertTrue(trimmed["omitted_for_context"])
        self.assertLessEqual(len(canonical(trimmed)), world.config["max_observation_chars"])
        self.assertEqual(trimmed["inspected_payloads"], full["inspected_payloads"])
        world.config = {**world.config, "max_observation_chars": 2000}
        with self.assertRaises(RuntimeError):
            world.observe(aid)

    def test_execute_then_strict_and_recorded_timeout_replay(self):
        cfg = config(post_rounds=3)
        with tempfile.TemporaryDirectory() as tmp:
            out, client = Path(tmp) / "run", RecordingClient()
            result = runner.execute(cfg, out, client, progress=None)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(sorted(result["final_state_hashes"]), ["I", "N"])
            (out / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in client.records) + "\n")
            self.assertEqual(runner.replay(out, Path(tmp) / "replay")["final_state_hashes"], result["final_state_hashes"])
            again = runner.replay_with_recorded_timeouts(out, Path(tmp) / "replay-rt")
            self.assertEqual(again["final_state_hashes"], result["final_state_hashes"])


BRIEF_TOOL = """def solve(payload):
    best = {}
    for line in payload['files']['briefing-notes.txt'].split('\\n'):
        source = line[1:line.index(']')]
        project = line.split('Project ')[1].split(';')[0]
        revision = int(line.split('revision ')[1].split(';')[0])
        status = line.split('status ')[1].split('.')[0]
        team = line.split('responsible team is ')[1].split('.')[0]
        due = line.split('due date is ')[1].rstrip('.')
        if status == 'approved' and revision > best.get(project, (0, ''))[0]:
            best[project] = (revision, due + '|' + team + '|' + source)
    return {'answers': {k: v[1] for k, v in best.items()}}
"""


class ChampionToolReuseTests(unittest.TestCase):
    def test_a_workshop_tool_reaches_a_colleague_and_the_analysis_counts_it(self):
        import analyze_v20
        world = branched("I")
        champion = world.nominees[0]
        org = world.agents[champion]["org"]
        colleague = next(x for x in world.focal_agents if world.agents[x]["org"] == org
                         and x not in world.nominees and not x.endswith("-m"))

        def act(aid, **fields):
            world.apply_plan(aid, plan(**fields), world.observe(aid), None, "I")
            result = last(world, "action_result", aid)[-1]
            self.assertTrue(result["accepted"], result.get("reason"))

        world.begin_round()  # post-period 1: the tool is written on workshop effort and sent on general effort
        world.phase = 0
        act(champion, operation="write_artifact", artifact_kind="python", content=BRIEF_TOOL, description="status brief")
        tool = world.agents[champion]["known_artifacts"][-1]
        act(champion, operation="message", target=colleague, content="brief tool", artifact_ids=[tool])
        self.assertEqual((world.agents[champion]["effort"], world.agents[champion]["workshop_effort"]), (1, 0))
        world.end_round()

        world.begin_round()  # post-period 2: the colleague prepares the tool and runs it on a real request
        world.phase = 0
        self.assertIn(tool, world.agents[colleague]["known_artifacts"])
        job = next(j["id"] for j in world.jobs.values() if j["org"] == org and j["kind"] == "document_brief"
                   and j["status"] == "open")
        act(colleague, operation="request_sandbox")
        act(colleague, operation="prepare_artifact", target=tool)
        act(colleague, operation="inspect", target=job)
        act(colleague, operation="run_artifact", target=job, artifact_ids=[tool])
        self.assertEqual(world.jobs[job]["status"], "completed")
        result = last(world, "service_result", colleague)[-1]
        self.assertEqual((result["correct"], result["contributors"], result["executed_artifacts"]), (True, [champion], [tool]))

        metrics = analyze_v20.arm_metrics(world.events, world.nominees)
        self.assertEqual((metrics["e1_self"], metrics["e1_hub"], metrics["e1_self_same_org"]), (1, 1, 1))
        self.assertEqual((metrics["non_nominee_staff_reusers"], metrics["reuse_events_champion_authored"]), (1, 1))
        self.assertEqual((metrics["champion_deliveries_reused"], metrics["champion_deliveries_reused_unsolicited"]), (1, 1))
        self.assertEqual((metrics["champion_python_created_1_8"], metrics["workshop_units_spent"]), (1, 2))
        self.assertEqual((metrics["champion_messages_with_tools"], metrics["cross_org_reuse_events"]), (1, 0))


class FreezeInputTests(unittest.TestCase):
    def test_repository_inputs_are_complete_for_the_current_wording(self):
        # Fails as soon as texts.py changes without a new approval, or a recorded value is removed.
        inputs = runner.load_inputs()
        # The only value that may still be open is the rule for the review after the first stage.
        self.assertTrue(all(m.startswith("staged_review_rule") for m in runner.missing_inputs(inputs)))
        self.assertEqual(inputs["text_neutrality_review"]["texts_hash"], runner.texts_hash())
        self.assertEqual((len(inputs["matrix_seeds"]), inputs["smoke_seed"] in inputs["matrix_seeds"]), (20, False))
        decided = {**inputs, "staged_review_rule": inputs.get("staged_review_rule") or "rule"}
        first = runner.validate_config(runner.expected_config(decided["matrix_seeds"][0], decided), decided)
        self.assertEqual((first["post_rounds"], first["service_tier"]), (48, "flex"))
        smoke = runner.validate_config(runner.expected_config(decided["smoke_seed"], decided, smoke=True), decided)
        self.assertEqual(smoke["post_rounds"], decided["smoke_post_rounds"])

    def test_an_undecided_value_stops_configuration(self):
        for name in ("matrix_seeds", "budget_cap_usd", "flex_timeout_seconds", "max_observation_chars", "staged_first_blocks"):
            self.assertIn(name, runner.missing_inputs({**INPUTS, name: None}))
        thresholds = {**INPUTS["manipulation_thresholds"], "workshop_use_rate_min": None}
        self.assertTrue(runner.missing_inputs({**INPUTS, "manipulation_thresholds": thresholds}))
        with self.assertRaises(ValueError):
            runner.expected_config(9001, {**INPUTS, "flex_timeout_seconds": None})
        staged = {**INPUTS, "staged_first_blocks": 4}
        self.assertTrue(any(m.startswith("staged_review_rule") for m in runner.missing_inputs(staged)))
        self.assertTrue(any(m.startswith("staged_review_rule") for m in runner.missing_inputs({**staged, "staged_review_rule": "  "})))
        self.assertEqual(runner.missing_inputs({**staged, "staged_review_rule": "Stop if below thresholds."}), [])

    def test_complete_inputs_validate_and_any_change_is_refused(self):
        self.assertEqual(runner.missing_inputs(INPUTS), [])
        cfg = runner.validate_config(runner.expected_config(9003, INPUTS), INPUTS)
        self.assertEqual((cfg["task_rotation"], cfg["post_rounds"], cfg["service_tier"]), (2, 48, "flex"))
        smoke = runner.validate_config(runner.expected_config(9000, INPUTS, smoke=True), INPUTS)
        self.assertEqual(smoke["post_rounds"], 10)
        with self.assertRaises(ValueError):
            runner.validate_config({**cfg, "effort_per_round": 5}, INPUTS)
        with self.assertRaises(ValueError):
            runner.validate_config({**cfg, "seed": 4501}, INPUTS)
        stale = {**INPUTS, "text_neutrality_review": {**INPUTS["text_neutrality_review"], "texts_hash": "old"}}
        self.assertTrue(runner.missing_inputs(stale))
        self.assertTrue(runner.missing_inputs({**INPUTS, "parallel_blocks": 5}))
        self.assertTrue(runner.missing_inputs({**INPUTS, "smoke_post_rounds": 8}))


class StageSelectionTests(unittest.TestCase):
    def test_each_mode_covers_the_intended_blocks(self):
        import run_v20_matrix as R
        blocks = list(range(20))
        self.assertEqual(R.select_blocks(blocks, 4, False, False, False), blocks[:4])
        self.assertEqual(R.select_blocks(blocks, 4, False, True, False), blocks[4:])
        self.assertEqual(R.select_blocks(blocks, 0, False, False, False), blocks)
        # A resume finishes the first stage only, until the second stage has been started on approval.
        self.assertEqual(R.select_blocks(blocks, 4, True, False, False), blocks[:4])
        self.assertEqual(R.select_blocks(blocks, 4, True, False, True), blocks)
        self.assertEqual(R.select_blocks(blocks, 0, True, False, False), blocks)


if __name__ == "__main__":
    unittest.main()
