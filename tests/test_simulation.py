"""Scripted fixtures verify machinery only. They are never simulation evidence."""

from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

from ai_champ_mas.analysis import summarize
from ai_champ_mas.provider import OpenAIClient, ProviderError, digest, load_key
from ai_champ_mas.runner import ROOT, execute, load_config, preflight, replay
from ai_champ_mas.schema import DECISION, TASK_OUTPUT, validate
from ai_champ_mas.tasks import correct, make_task
from ai_champ_mas.world import World, AGENT_PROMPT


def decision(action="wait", **changes):
    value = {"action": action, "task_id": None, "target_id": None, "artifact_ids": [],
             "content": "", "answers": [], "scope": None, "review_result": None,
             "support_event_id": None, "messages": [], "brief_reason": "test fixture",
             "memory_note": "test fixture"}
    value.update(changes)
    return value


class Script:
    is_live = False

    def __init__(self, outputs=()):
        self.outputs = list(outputs)
        self.calls, self.usage, self.observations = 0, {}, []

    def complete(self, system, observation, schema, metadata):
        self.calls += 1
        self.observations.append(deepcopy(observation))
        if not self.outputs:
            raise AssertionError("Script exhausted; do not invent behavior")
        value = self.outputs.pop(0)
        validate(value, schema)
        return deepcopy(value)


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "configs/smoke.json")
        self.world = World(self.config)

    def act(self, actor, action="wait", client=None, **kwargs):
        self.world.resolve(actor, decision(action, **kwargs), self.world.observe(actor), client or Script(), "test")

    def test_schema_rejects_extra_fields_and_oversized_messages(self):
        bad = decision(unexpected="invented")
        with self.assertRaises(ValueError):
            validate(bad, DECISION)
        with self.assertRaises(ValueError):
            validate(decision(messages=[{"recipient_id": "x", "text": "x"}] * 3), DECISION)

    def test_task_generation_is_stable_and_duplicate_answers_fail(self):
        t = make_task(41, 0, "org0-s0")
        self.assertEqual(t, make_task(41, 0, "org0-s0"))
        answers = [{"id": k, "value": v} for k, v in t["truth"].items()]
        self.assertTrue(correct(t, answers))
        self.assertFalse(correct(t, answers + answers[:1]))

    def test_branch_clones_prefix_without_state_sharing(self):
        self.world.begin_round()
        prefix = deepcopy(self.world.snapshot())
        n, i = self.world.branch(False), self.world.branch(True)
        i.agents["org0-s0"]["certified"] = True
        self.assertFalse(n.agents["org0-s0"]["certified"])
        self.assertEqual(prefix, self.world.snapshot())
        n.begin_round()
        i.begin_round()
        self.assertEqual(n.tasks, i.tasks)

    def test_hidden_truth_and_arm_identifiers_never_enter_observation(self):
        self.world.begin_round()
        obs = self.world.observe("org0-s0")
        self.assertNotIn('"truth"', json.dumps(obs))
        self.assertNotIn('"arm"', json.dumps(obs))
        self.assertNotIn("nominees", obs)
        self.assertTrue(all(t["owner"] == "org0-s0" for t in obs["open_tasks"]))

    def test_messages_delayed_and_private(self):
        self.world.begin_round()
        self.act("org0-s0", "coach", target_id="org0-s1", content="Check exclusions")
        self.assertFalse(self.world.observe("org0-s1")["messages"])
        self.world.begin_round()
        self.assertEqual(self.world.observe("org0-s1")["messages"][0]["text"], "Check exclusions")
        self.assertFalse(self.world.observe("org0-s2")["messages"])

    def test_all_decisions_see_frozen_round(self):
        outputs = [decision(messages=[{"recipient_id": "org0-m", "text": "hello"}])] * 12
        # Recipient validity depends on actor; the timing assertion is independent of this.
        client = Script(outputs)
        self.world.step(client, "N")
        self.assertTrue(all(not obs["messages"] for obs in client.observations))
        self.assertTrue(any(e["kind"] == "message_sent" for e in self.world.events))

    def test_no_intervention_still_allows_ai_and_spontaneous_sharing(self):
        self.world = self.world.branch(False)
        self.world.begin_round()
        self.assertIn("use_ai", self.world.available(self.world.agents["org0-s0"]))
        self.assertNotIn("attend_training", self.world.available(self.world.agents["org0-s0"]))
        self.assertIn("org1-s0", self.world.agents["org0-s0"]["contacts"])

    def test_invisible_artifact_and_unpermitted_recipient_rejected(self):
        self.world.begin_round()
        self.act("org0-s0", "create_artifact", content="Useful workflow")
        self.act("org0-s1", "use_ai", task_id=self.world.observe("org0-s1")["open_tasks"][0]["id"],
                 artifact_ids=["artifact-0000"])
        self.assertFalse(self.world.events[-1]["accepted"])
        self.act("org0-s1", "coach", target_id="org2-s2", content="hello")
        self.assertFalse(self.world.events[-1]["accepted"])

    def test_local_publication_retrieval_and_lineage(self):
        self.world.begin_round()
        self.act("org0-s0", "create_artifact", content="Generic instructions")
        self.world.begin_round()
        self.act("org0-s0", "publish", artifact_ids=["artifact-0000"], scope="organization")
        self.world.begin_round()
        self.act("org0-s1", "retrieve", artifact_ids=["artifact-0000"])
        self.assertFalse(self.world.agents["org0-s1"]["known_artifacts"])
        self.world.begin_round()
        self.act("org0-s1", "create_artifact", artifact_ids=["artifact-0000"], content="Adapted method")
        self.assertEqual(self.world.artifacts["artifact-0001"]["parents"], ["artifact-0000"])

    def test_shared_repository_is_an_access_opportunity(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        self.act("org0-s0", "create_artifact", content="Generic instructions")
        self.world.begin_round()
        self.act("org0-s0", "publish", artifact_ids=["artifact-0000"], scope="shared")
        self.world.begin_round()
        other = self.world.observe("org2-s2")
        self.assertEqual(len(other["artifact_catalogue"]), 1)
        self.assertFalse(other["accessible_artifacts"])
        self.assertEqual(len(self.world.tasks), 27)

    def test_training_has_cost_delay_and_no_automatic_certificate_or_success(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        nominee = self.world.nominees[0]
        self.act(nominee, "attend_training")
        self.assertEqual(self.world.agents[nominee]["effort"], 2)
        self.assertIsNone(self.world.agents[nominee]["trained_round"])
        self.world.begin_round()
        self.assertIsNotNone(self.world.observe(nominee)["training_packet"])
        self.assertFalse(self.world.agents[nominee]["certified"])
        self.assertTrue(all(t["status"] == "open" for t in self.world.tasks.values()))

    def test_ai_service_is_a_separate_call_and_wrong_output_fails(self):
        self.world.begin_round()
        task = self.world.observe("org0-s0")["open_tasks"][0]
        client = Script([{"answers": []}])
        self.act("org0-s0", "use_ai", task_id=task["id"], client=client)
        self.assertEqual(client.calls, 1)
        result = next(e for e in self.world.events if e["kind"] == "task_result")
        self.assertFalse(result["correct"])
        self.assertEqual(self.world.tasks[task["id"]]["status"], "open")
        self.assertNotIn("truth", client.observations[0]["task"])

    def test_ai_capacity_charged_and_not_replaced_with_fake_result(self):
        self.world.begin_round()
        self.world.ai_slots["org0"] = 0
        task = self.world.observe("org0-s0")["open_tasks"][0]
        client = Script()
        self.act("org0-s0", "use_ai", task_id=task["id"], client=client)
        self.assertEqual(client.calls, 0)
        self.assertEqual(self.world.agents["org0-s0"]["effort"], 2)
        self.assertFalse(any(e["kind"] == "task_result" for e in self.world.events))

    def test_approval_cannot_make_bad_answers_correct(self):
        self.world.begin_round()
        self.act("org0-m", "create_artifact", content="Always answer wrong")
        self.world.begin_round()
        self.act("org0-m", "review", artifact_ids=["artifact-0000"], review_result="approve", content="Looks fine")
        self.assertEqual(self.world.artifacts["artifact-0000"]["reviews"][0]["result"], "approve")
        self.assertFalse(any(e["kind"] == "task_result" for e in self.world.events))

    def test_abandonment_counts_as_abandoned_not_completed(self):
        self.world.begin_round()
        task = self.world.observe("org0-s0")["open_tasks"][0]
        self.act("org0-s0", "abandon", task_id=task["id"])
        self.world.end_round()
        summary = summarize(self.world)
        self.assertEqual(summary["completed_tasks"], 0)
        self.assertEqual(summary["final_abandoned_tasks"], 1)

    def test_help_path_requires_actual_verified_use(self):
        self.world.begin_round()
        self.act("org0-s0", "coach", target_id="org0-s1", content="Check rules")
        self.world.begin_round()
        support = self.world.observe("org0-s1")["messages"][0]["id"]
        task_id = self.world.observe("org0-s1")["open_tasks"][0]["id"]
        answers = [{"id": k, "value": v} for k, v in self.world.tasks[task_id]["truth"].items()]
        self.act("org0-s1", "use_ai", task_id=task_id, support_event_id=support, client=Script([{"answers": answers}]))
        self.world.begin_round()
        task_id = self.world.observe("org0-s1")["open_tasks"][0]["id"]
        answers = [{"id": k, "value": v} for k, v in self.world.tasks[task_id]["truth"].items()]
        self.act("org0-s1", "use_ai", task_id=task_id, client=Script([{"answers": answers}]))
        self.world.begin_round()
        self.act("org0-s1", "coach", target_id="org0-s2", content="Check exclusions")
        path = summarize(self.world)["peer_paths"][0]
        self.assertTrue(path["later_use_without_cited_coaching_event"])
        self.assertTrue(path["onward_coaching_event"])

    def test_invalid_support_citation_does_not_become_diffusion(self):
        self.world.begin_round()
        task_id = self.world.observe("org0-s1")["open_tasks"][0]["id"]
        self.act("org0-s1", "use_ai", task_id=task_id, support_event_id="invented")
        self.assertFalse(self.world.events[-1]["accepted"])
        self.assertFalse(summarize(self.world)["peer_paths"])

    def test_withdrawal_removes_extra_capacity_but_retains_documents(self):
        self.world = self.world.branch(True)
        for _ in range(4):
            self.world.begin_round()
        self.assertFalse(self.world.feature("training"))
        self.assertTrue(self.world.feature("repository"))
        self.assertEqual(self.world.ai_slots["org0"], self.config["base_ai_slots_per_org"])

    def test_hackathon_contacts_are_delayed_and_create_no_automatic_artifact(self):
        self.world = self.world.branch(True)
        self.world.config["hackathon_capacity"] = 2
        self.world.begin_round()
        self.act("org0-s1", "create_artifact", content="A method to discuss")
        self.world.begin_round()
        self.world.begin_round()
        self.act("org0-s1", "join_hackathon", artifact_ids=["artifact-0000"])
        self.act("org2-s2", "join_hackathon")
        self.act("org1-s2", "join_hackathon")
        self.world.end_round()
        self.assertNotIn("org0-s1", self.world.agents["org2-s2"]["contacts"])
        self.world.begin_round()
        self.assertIn("org0-s1", self.world.agents["org2-s2"]["contacts"])
        self.assertNotIn("org0-s1", self.world.agents["org1-s2"]["contacts"])
        self.assertIn("artifact-0000", self.world.agents["org2-s2"]["known_artifacts"])
        self.assertEqual(len(self.world.artifacts), 1)

    def test_completed_instruction_allows_only_pending_assessment_request(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        actor = self.world.nominees[0]
        self.act(actor, "attend_training")
        self.world.begin_round()
        self.assertNotIn("request_certification", self.world.observe(actor)["available_actions"])
        self.act(actor, "attend_training")
        self.world.begin_round()
        self.act(actor, "request_certification")
        self.assertTrue(self.world.agents[actor]["certification_requested"])
        self.assertFalse(self.world.agents[actor]["certified"])
        self.assertFalse(any(e["kind"] == "certificate_earned" for e in self.world.events))
        self.assertEqual(self.world.config["model"], "gpt-6-luna")

    def test_cross_org_reuse_is_counted_only_after_correct_service_output(self):
        self.world.begin_round()
        self.act("org0-s0", "create_artifact", content="Prioritize emergency cases")
        self.world.begin_round()
        self.act("org0-s0", "coach", target_id="org1-s0", content="Try this", artifact_ids=["artifact-0000"])
        self.world.begin_round()
        task_id = self.world.observe("org1-s0")["open_tasks"][0]["id"]
        answers = [{"id": k, "value": v} for k, v in self.world.tasks[task_id]["truth"].items()]
        client = Script([{"answers": answers}])
        self.act("org1-s0", "use_ai", task_id=task_id, artifact_ids=["artifact-0000"], client=client)
        self.assertEqual(client.observations[0]["workflow_instructions"], "Prioritize emergency cases")
        self.assertEqual(summarize(self.world)["verified_cross_organization_reuses"], 1)

    def test_same_round_artifact_is_not_visible_to_other_decisions(self):
        self.world.begin_round()
        frozen = self.world.observe("org0-s1")
        self.act("org0-s0", "create_artifact", content="new")
        self.world.resolve("org0-s1", decision("create_artifact", artifact_ids=["artifact-0000"],
            content="invented reuse"), frozen, Script(), "N")
        self.assertFalse(self.world.events[-1]["accepted"])

    def test_messages_cannot_bypass_effort_limit(self):
        self.world.begin_round()
        actor = "org0-s0"
        self.world.agents[actor]["effort"] = 1
        self.act(actor, "coach", target_id="org0-s1", content="advice",
                 messages=[{"recipient_id": "org0-s2", "text": "extra"}])
        self.assertFalse(self.world.events[-1]["accepted"])
        self.assertFalse(self.world.pending)

    def test_no_central_reviewer_or_global_private_catalogue(self):
        self.assertEqual(len(self.world.agents), 12)
        self.assertEqual({a["role"] for a in self.world.agents.values()}, {"staff", "manager"})
        self.assertNotIn("reviewer", self.world.agents)
        self.world.begin_round()
        self.act("org0-s1", "create_artifact", content="local")
        self.world.begin_round()
        self.act("org0-s1", "publish", artifact_ids=["artifact-0000"], scope="organization")
        self.assertFalse(self.world.observe("org1-m")["artifact_catalogue"])

    def test_training_creates_next_round_contacts_but_no_messages_or_artifacts(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        first, second = self.world.nominees[:2]
        before = deepcopy(self.world.agents[first]["contacts"])
        self.act(first, "attend_training")
        self.act(second, "attend_training")
        self.world.end_round()
        self.assertEqual(self.world.agents[first]["contacts"], before)
        self.assertFalse(self.world.artifacts)
        self.assertFalse(any(e["kind"] == "message_sent" for e in self.world.events))
        self.world.begin_round()
        self.assertIn(second, self.world.agents[first]["contacts"])
        self.assertIn(first, self.world.agents[second]["contacts"])
        self.assertFalse(self.world.agents[first]["messages"])
        self.act(first, "ask_help", target_id=second, content="How do you check a workflow?")
        self.assertEqual(len(summarize(self.world)["education_exchange_paths"]), 1)

    def test_different_course_cohorts_do_not_get_automatic_introductions(self):
        self.world.config["training_cohort_count"] = 2
        self.world = World(self.world.config).branch(True)
        self.world.begin_round()
        for actor in self.world.nominees:
            self.act(actor, "attend_training")
        self.world.end_round()
        for event in (e for e in self.world.events if e["kind"] == "training_coattendance"):
            self.assertEqual(self.world.training_cohorts[event["actor"]], self.world.training_cohorts[event["peer"]])

    def test_nonattendance_and_capacity_failure_do_not_create_course_contacts(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        self.world.training_slots = 1
        first, second, absent = self.world.nominees
        self.act(first, "attend_training")
        self.act(second, "attend_training")
        self.world.end_round()
        self.world.begin_round()
        self.assertEqual(self.world.agents[first]["training_sessions_received"], [0])
        self.assertFalse(self.world.agents[second]["training_sessions_received"])
        self.assertFalse(self.world.agents[absent]["training_sessions_received"])
        self.assertFalse(any(e["kind"] == "training_coattendance" for e in self.world.events))

    def test_training_network_ablation_preserves_instruction(self):
        self.world.config["components"].remove("training_network")
        self.world = self.world.branch(True)
        self.world.begin_round()
        first, second = self.world.nominees[:2]
        for actor in [first, second]:
            self.act(actor, "attend_training")
        self.world.end_round()
        self.world.begin_round()
        self.assertIsNotNone(self.world.observe(first)["training_packet"])
        self.assertFalse(any(e["kind"] == "training_coattendance" for e in self.world.events))

    def test_missing_session_stays_missing_and_cannot_request_assessment(self):
        self.world = self.world.branch(True)
        actor = self.world.nominees[0]
        self.world.begin_round()
        self.world.begin_round()
        self.act(actor, "attend_training")
        self.world.end_round()
        self.world.begin_round()
        self.assertEqual(self.world.agents[actor]["training_sessions_received"], [1])
        self.assertNotIn("request_certification", self.world.observe(actor)["available_actions"])
        self.assertNotIn("attend_training", self.world.observe(actor)["available_actions"])

    def test_prior_champions_are_same_ordinary_staff_in_both_arms(self):
        n, i = self.world.branch(False), self.world.branch(True)
        self.assertEqual(n.alumni, i.alumni)
        self.assertFalse(set(i.alumni) & set(i.nominees))
        self.assertEqual(n.agents, i.agents)
        for actor in i.alumni:
            self.assertEqual(i.agents[actor]["role"], "staff")
            self.assertEqual(i.agents[actor]["prior_certification_year"], 2025)
        n.begin_round()
        i.begin_round()
        self.assertNotIn("give_guest_lecture", n.observe(n.alumni[0])["available_actions"])
        self.assertIn("give_guest_lecture", i.observe(i.alumni[0])["available_actions"])

    def test_alumni_lecture_needs_llm_action_and_reaches_only_attendees_next_round(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        guest, student, absent = self.world.alumni[0], self.world.nominees[1], self.world.nominees[2]
        self.act(student, "attend_training")
        self.act(guest, "give_guest_lecture", target_id=self.world.training_cohorts[student], content="Check excluded rows.")
        self.world.end_round()
        self.assertFalse(self.world.agents[student]["messages"])
        self.world.begin_round()
        lecture = self.world.agents[student]["messages"][0]
        self.assertEqual(lecture["message_kind"], "guest_lecture")
        self.assertEqual(lecture["text"], "Check excluded rows.")
        self.assertFalse(self.world.agents[absent]["messages"])
        self.assertIn(guest, self.world.agents[student]["contacts"])
        self.assertIn(student, self.world.agents[guest]["contacts"])
        self.assertFalse(self.world.artifacts)
        self.act(student, "ask_help", target_id=guest, content="Could you explain your checking method?")
        path = summarize(self.world)["alumni_lecture_paths"][0]
        self.assertEqual(path["lecturer_certification_year"], 2025)
        self.assertTrue(path["followup_messages_to_lecturer"])

    def test_lecture_participation_not_imposed_on_alumni(self):
        self.world = self.world.branch(True)
        self.world.begin_round()
        for actor in self.world.nominees:
            self.act(actor, "attend_training")
        self.world.end_round()
        self.assertFalse(any(e["kind"] == "guest_lecture_offered" for e in self.world.events))
        self.assertFalse(any(e["kind"] == "message_sent" for e in self.world.events))

    def test_guest_slots_and_network_ablation_do_not_suppress_lecture_content(self):
        self.world.config["components"].remove("training_network")
        self.world = self.world.branch(True)
        self.world.begin_round()
        student = self.world.nominees[0]
        self.act(student, "attend_training")
        before = deepcopy(self.world.agents[student]["contacts"])
        for guest in self.world.alumni[:2]:
            self.act(guest, "give_guest_lecture", target_id=self.world.training_cohorts[student], content="A concrete tip")
        self.world.end_round()
        self.world.begin_round()
        self.assertEqual(len(self.world.agents[student]["messages"]), 1)
        self.assertEqual(self.world.agents[student]["contacts"], before)
        summary = summarize(self.world)
        self.assertEqual(summary["guest_lectures_admitted"], 1)
        self.assertEqual(summary["guest_lectures_offered"], 2)

    def test_lecture_can_link_to_verified_use_and_onward_organization_coaching(self):
        self.world = self.world.branch(True)
        guest, student = self.world.alumni[0], self.world.nominees[1]
        self.world.begin_round()
        self.act(student, "attend_training")
        self.act(guest, "give_guest_lecture", target_id=self.world.training_cohorts[student], content="Verify exception rules.")
        self.world.end_round()
        self.world.begin_round()
        lecture = self.world.agents[student]["messages"][0]
        self.act(student, "attend_training")
        self.world.end_round()
        self.world.begin_round()
        task_id = self.world.observe(student)["open_tasks"][0]["id"]
        answers = [{"id": k, "value": v} for k, v in self.world.tasks[task_id]["truth"].items()]
        self.act(student, "use_ai", task_id=task_id, support_event_id=lecture["id"], client=Script([{"answers": answers}]))
        self.world.end_round()
        self.world.begin_round()
        peer = next(a["id"] for a in self.world.agents.values() if a["org"] == self.world.agents[student]["org"]
                    and a["role"] == "staff" and a["id"] != student)
        self.act(student, "coach", target_id=peer, content="Check exception rules before submitting.")
        summary = summarize(self.world)
        self.assertTrue(summary["alumni_lecture_paths"][0]["verified_use_citing_lecture"])
        self.assertTrue(summary["alumni_lecture_paths"][0]["later_coaching_inside_organization"])
        self.assertTrue(summary["peer_paths"][0]["mentor_was_certified"])
        self.assertEqual(summary["peer_paths"][0]["assistance_kind"], "guest_lecture")

    def test_alumni_lecture_ablation_retains_prior_certified_staff(self):
        self.world.config["components"].remove("alumni_lectures")
        self.world = self.world.branch(True)
        self.world.begin_round()
        guest = self.world.alumni[0]
        self.assertTrue(self.world.agents[guest]["certified"])
        self.assertNotIn("give_guest_lecture", self.world.observe(guest)["available_actions"])
        self.assertIn("coach", self.world.observe(guest)["available_actions"])


class ProviderAndRunnerTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "configs/smoke.json")

    def response(self, value, status="completed"):
        return io.BytesIO(json.dumps({"status": status, "id": "response-test", "model": "gpt-6-luna",
            "usage": {"input_tokens": 10, "output_tokens": 20}, "output": [{"type": "message", "content": [
                {"type": "output_text", "text": json.dumps(value)}]}]}).encode())

    def test_request_uses_requested_model_effort_and_no_key_is_logged(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "calls.jsonl"
            client = OpenAIClient(self.config, path, "test-secret-not-a-real-key")
            with patch.object(client.opener, "open", return_value=self.response(decision())) as call:
                client.complete(AGENT_PROMPT, {}, DECISION, {})
            body = json.loads(call.call_args.args[0].data)
            self.assertEqual(body["model"], "gpt-6-luna")
            self.assertEqual(body["reasoning"], {"effort": "medium"})
            self.assertFalse(body["store"])
            self.assertNotIn("test-secret", path.read_text())
            self.assertEqual(client.usage["output_tokens"], 20)

    def test_caps_stop_before_network_and_do_not_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            client = OpenAIClient(self.config, Path(d) / "calls.jsonl", "test")
            client.calls = self.config["max_calls"]
            with patch.object(client.opener, "open") as network:
                with self.assertRaises(ProviderError):
                    client.complete("x", {}, DECISION, {})
                network.assert_not_called()
            client.calls = 0
            client.config = {**self.config, "max_input_chars": 10}
            with self.assertRaises(ProviderError):
                client.complete("x", {}, DECISION, {})

    def test_incomplete_response_stops_and_is_logged(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "calls.jsonl"
            client = OpenAIClient(self.config, path, "test")
            with patch.object(client.opener, "open", return_value=self.response({}, "incomplete")):
                with self.assertRaises(ProviderError):
                    client.complete("x", {}, DECISION, {})
            self.assertIn('"status":"incomplete"', path.read_text())

    def test_http_error_does_not_leak_error_body_or_retry(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "calls.jsonl"
            client = OpenAIClient(self.config, path, "test")
            failure = urllib.error.HTTPError("url", 401, "sensitive", {}, None)
            with patch.object(client.opener, "open", side_effect=failure) as network:
                with self.assertRaisesRegex(ProviderError, "HTTP 401"):
                    client.complete("x", {}, DECISION, {})
                self.assertEqual(network.call_count, 1)
            self.assertNotIn("sensitive", path.read_text())

    def test_missing_key_never_starts_a_run(self):
        with self.assertRaises(ProviderError):
            OpenAIClient(self.config, Path("unused"), "")

    def test_quota_error_code_is_retained_without_error_message(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "calls.jsonl"
            client = OpenAIClient(self.config, path, "test")
            body = io.BytesIO(json.dumps({"error": {"code": "insufficient_quota",
                "type": "insufficient_quota", "message": "sensitive account detail"}}).encode())
            failure = urllib.error.HTTPError("url", 429, "error", {}, body)
            with patch.object(client.opener, "open", side_effect=failure):
                with self.assertRaisesRegex(ProviderError, "insufficient_quota"):
                    client.complete("x", {}, DECISION, {})
            self.assertIn("insufficient_quota", path.read_text())
            self.assertNotIn("sensitive", path.read_text())

    def test_env_reader_does_not_execute_or_load_other_variables(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            path = Path(d) / ".env"
            path.write_text('UNRELATED=value\nOPENAI_API_KEY="literal-$(no-execution)"\n')
            self.assertEqual(load_key(path), "literal-$(no-execution)")

    def test_run_failure_preserves_partial_state_without_comparison(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "run"
            with self.assertRaises(AssertionError):
                execute(self.config, output, Script())
            manifest = json.loads((output / "manifest.json").read_text())
            self.assertEqual(manifest["status"], "incomplete")
            self.assertTrue((output / "incomplete-shared.json").exists())
            self.assertFalse((output / "comparison.json").exists())

    def test_full_fixture_run_and_exact_replay(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "run"
            client = OpenAIClient(self.config, output / "calls.jsonl", "test")
            client.is_live = False  # The explicit stub is not empirical LLM evidence.
            with patch.object(client.opener, "open", side_effect=lambda *a, **k: self.response(decision())):
                manifest = execute(self.config, output, client)
            self.assertEqual(manifest["status"], "completed")
            self.assertEqual(manifest["calls"], 108)
            self.assertFalse(manifest["live_llm"])
            events = [json.loads(line) for line in (output / "shared/events.jsonl").read_text().splitlines()]
            self.assertEqual(sum(e["kind"] == "prior_certification_recorded" for e in events), 3)
            self.assertEqual(len(set(manifest["arm_prefix_hashes"].values())), 1)
            result = replay(output, Path(d) / "replay", progress=None)
            self.assertEqual(manifest["final_state_hashes"], result["final_state_hashes"])
            comparison = json.loads((output / "comparison.json").read_text())
            self.assertEqual(comparison["differences"]["verified_ai_tasks"], 0)

    def test_config_ablation_and_preflight_counts(self):
        info = preflight(self.config)
        self.assertEqual((info["agents"], info["decision_calls"], info["max_total_calls"]), (12, 108, 189))
        cfg = {**self.config, "components": []}
        world = World(cfg).branch(True)
        world.begin_round()
        self.assertFalse(world.feature("training"))
        self.assertFalse(world.feature("repository"))


if __name__ == "__main__":
    unittest.main()
