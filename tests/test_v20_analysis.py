"""Unit tests for the prespecified v2.0 analysis on hand-built event logs. No model/API call."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_v20 as A  # noqa: E402

NOMINEES = ["org0-s0", "org1-s0", "org2-s0"]
THRESHOLDS = {"workshop_use_rate_min": 0.4, "exchange_participation_min": {"champions": 0.3, "alumni": 0.5, "others": 0.1}}


def at(period):
    return A.POST_START + period - 1


def run(actor, period, tools, authors, org=None):
    return {"kind": "service_result", "round": at(period), "actor": actor, "correct": True, "method": "run_artifact",
            "executed_artifacts": tools, "contributors": authors, "service_org": org or A.org_of(actor)}


def treated_events():
    events = [{"kind": "service_request_arrived", "round": at(1), "actor": None, "org": "org0"} for _ in range(10)]
    events += [{"kind": "service_request_arrived", "round": at(1), "actor": None, "org": "external1"} for _ in range(2)]
    events += [{"kind": "workshop_effort_granted", "round": at(1), "actor": a, "units": 2} for a in NOMINEES]
    events += [
        {"kind": "workshop_effort_spent", "round": at(1), "actor": "org0-s0", "units": 2, "operation": "write_artifact"},
        {"kind": "workshop_effort_spent", "round": at(1), "actor": "org1-s0", "units": 1, "operation": "inspect"},
        {"kind": "artifact_created", "round": at(2), "actor": "org0-s0", "artifact_id": "tA", "kind_of_artifact": "python"},
        {"kind": "artifact_created", "round": at(2), "actor": "mentor-0", "artifact_id": "tM", "kind_of_artifact": "python"},
        {"kind": "artifact_created", "round": at(11), "actor": "org1-s1", "artifact_id": "tO", "kind_of_artifact": "python"},
        {"kind": "service_result", "round": at(3), "actor": "org1-s1", "correct": True, "method": "submit",
         "executed_artifacts": [], "contributors": [], "service_org": "org1"},
        # org0-s1 asks first; the champion then sends the alumnus tool. org1-m never asked.
        {"kind": "message_sent", "round": at(2), "actor": "org0-s1", "target": "org0-s0", "artifact_ids": []},
        {"kind": "message_sent", "round": at(4), "actor": "org0-s0", "target": "org0-s1", "artifact_ids": ["tM"]},
        {"kind": "effort_spent", "round": at(4), "actor": "org0-s0", "operation": "message", "units": 1},
        {"kind": "message_received", "round": at(5), "actor": "org0-s1", "sender": "org0-s0", "artifact_ids": ["tM"]},
        {"kind": "message_received", "round": at(5), "actor": "org1-m", "sender": "org1-s0", "artifact_ids": ["tM"]},
        {"kind": "exchange_held", "round": at(9), "actor": None, "post_period": 9,
         "participants": ["org0-s0", "mentor-0", "org1-s1"], "topics": 3, "tools_listed": 1},
        {"kind": "effort_spent", "round": at(9), "actor": "org0-s0", "operation": "join_exchange", "units": 2},
        run("org0-s1", 11, ["tA"], ["org0-s0"]),          # champion tool, same organization
        run("org0-s1", 12, ["tM"], ["mentor-0"]),         # alumnus tool carried by the champion, requested
        run("org1-m", 12, ["tM"], ["mentor-0"]),          # alumnus tool carried by a champion, unsolicited
        run("org2-s1", 13, ["tA"], ["org0-s0"]),          # champion tool, other organization
        run("mentor-1", 14, ["tA"], ["org0-s0"]),         # alumnus reuses a champion tool on own work
        run("org0-s0", 15, ["tA"], ["org0-s0"]),          # the champion's own use is not reuse
        {"kind": "period_budget", "round": at(48), "actor": "org0-s0"},
    ]
    return events


def control_events():
    events = [{"kind": "service_request_arrived", "round": at(1), "actor": None, "org": "org0"} for _ in range(10)]
    return events + [{"kind": "period_budget", "round": at(48), "actor": "org0-s0"}]


def write_block(root, seed, status="completed", treated=None, control=None, suffix=""):
    folder = root / f"runs/autonomy-v20-seed{seed}{suffix}"
    for arm, events in (("N", control or control_events()), ("I", treated or treated_events())):
        (folder / arm).mkdir(parents=True)
        (folder / arm / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    (folder / "manifest.json").write_text(json.dumps({"status": status, "nominees": NOMINEES}))


class ArmMetricTests(unittest.TestCase):
    def setUp(self):
        self.m = A.arm_metrics(treated_events(), NOMINEES)

    def test_confirmatory_measures(self):
        self.assertEqual((self.m["e1_self"], self.m["e1_hub"], self.m["non_nominee_staff_reusers"]), (2, 3, 2))
        self.assertEqual((self.m["cross_org_reuse_events"], self.m["completed_internal_9_48"]), (4, 5))
        self.assertEqual((self.m["completed_internal_1_48"], self.m["completed_external_1_48"]), (6, 1))

    def test_reuse_by_author_class_and_reach(self):
        self.assertEqual((self.m["reuse_events"], self.m["self_tool_events"]), (5, 1))
        self.assertEqual((self.m["reuse_events_champion_authored"], self.m["reuse_events_mentor_authored"],
                          self.m["reuse_events_other_internal_authored"]), (3, 2, 0))
        self.assertEqual((self.m["e1_self_same_org"], self.m["e1_self_other_org"]), (1, 1))
        self.assertEqual((self.m["e1_hub_same_org"], self.m["e1_hub_other_org"]), (2, 1))

    def test_requested_and_unsolicited_deliveries(self):
        self.assertEqual((self.m["champion_deliveries_reused"], self.m["champion_deliveries_reused_after_request"],
                          self.m["champion_deliveries_reused_unsolicited"]), (2, 1, 1))

    def test_execution_checks_and_cost_side(self):
        self.assertEqual((self.m["workshop_units_granted"], self.m["workshop_units_spent"], self.m["workshop_use_rate"]),
                         (6, 3, 0.5))
        self.assertEqual(self.m["exchange_events"], [{"post_period": 9, "participants": 3, "champions": 1, "alumni": 1,
                                                       "others": 1, "tools_listed": 1}])
        self.assertEqual((self.m["champion_python_created_1_8"], self.m["champion_python_created_9_48"],
                          self.m["other_internal_python_created"], self.m["mentor_python_created"]), (1, 0, 1, 1))
        self.assertEqual((self.m["champion_messages"], self.m["champion_messages_with_tools"],
                          self.m["champion_sharing_effort"], self.m["completed_by_champions_1_48"]), (1, 1, 3, 1))
        self.assertEqual((self.m["open_backlog_internal_end"], self.m["open_backlog_external_end"]), (4, 1))

    def test_a_delivery_sent_before_the_request_arrives_is_unsolicited(self):
        events = [e for e in treated_events() if not (e["kind"] == "message_sent" and e["actor"] == "org0-s1")]
        events.insert(0, {"kind": "message_sent", "round": at(4), "actor": "org0-s1", "target": "org0-s0", "artifact_ids": []})
        m = A.arm_metrics(events, NOMINEES)
        self.assertEqual((m["champion_deliveries_reused_after_request"], m["champion_deliveries_reused_unsolicited"]), (0, 2))


class SuiteTests(unittest.TestCase):
    def test_six_concordant_blocks_reject_and_use_the_fixed_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for seed in range(1, 7):
                write_block(root, seed)
            write_block(root, 7, status="incomplete")
            short = [e for e in treated_events() if e["kind"] != "period_budget"]
            write_block(root, 8, treated=short)
            result = A.analyse(root, seeds=range(1, 10), thresholds=THRESHOLDS)
            self.assertEqual(result["blocks_analysed"], 6)
            self.assertEqual(result["excluded"], [{"seed": 7, "status": "incomplete"}, {"seed": 8, "status": "short_arm"},
                                                  {"seed": 9, "status": "not_run"}])
            p1 = result["primary_P1"]
            self.assertEqual((p1["metric"], p1["differences"]), ("e1_self", [2] * 6))
            self.assertAlmostEqual(p1["p_two_sided"], 2 / 64)
            self.assertTrue(p1["reject_at_0.05"])
            self.assertEqual(p1["prespecified_reading"], A.PRESPECIFIED_READINGS["I_gt_N"])
            secondary = {r["id"]: r for r in result["secondary_Holm"]}
            self.assertEqual({k: v["mean_difference"] for k, v in secondary.items()}, {"S1": 3, "S2": 2, "S3": 4, "S4": 5})
            self.assertFalse(any(r["holm_reject"] for r in secondary.values()))  # 2/64 exceeds 0.05/4
            checks = result["execution_checks"]
            self.assertEqual((checks["workshop_use_rate"], checks["below_threshold"]), (0.5, []))
            self.assertAlmostEqual(checks["exchange_participation"]["others"], 1 / 9)
            totals = result["descriptives_no_tests"]["totals_by_arm"]
            self.assertEqual((totals["I"]["reuse_events_champion_authored"], totals["N"]["reuse_events"]), (18, 0))

    def test_resumed_folder_is_used_and_non_rejection_is_inconclusive_with_the_uptake_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_block(root, 1)
            write_block(root, 2, status="incomplete")
            write_block(root, 2, suffix="-resume1")
            strict = {**THRESHOLDS, "workshop_use_rate_min": 0.9}
            result = A.analyse(root, seeds=[1, 2], thresholds=strict)
            self.assertEqual(result["blocks_analysed"], 2)
            p1 = result["primary_P1"]
            self.assertFalse(p1["reject_at_0.05"])
            self.assertEqual(p1["prespecified_reading"], A.PRESPECIFIED_READINGS["inconclusive"] + A.UPTAKE_NOTE)
            self.assertEqual(result["execution_checks"]["below_threshold"], ["workshop_use_rate"])
            relaxed = A.analyse(root, seeds=[1, 2], thresholds=THRESHOLDS)
            self.assertEqual(relaxed["primary_P1"]["prespecified_reading"], A.PRESPECIFIED_READINGS["inconclusive"])

    def test_a_negative_result_uses_the_displacement_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for seed in range(1, 7):
                write_block(root, seed, treated=control_events(), control=treated_events())
            p1 = A.analyse(root, seeds=range(1, 7), thresholds=None)["primary_P1"]
            self.assertEqual((p1["mean_difference"], p1["prespecified_reading"]), (-2, A.PRESPECIFIED_READINGS["I_lt_N"]))

    def test_the_execution_report_shows_take_up_and_no_outcome(self):
        import check_v20_execution as C
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_block(root, 1)
            write_block(root, 2, status="incomplete")
            out = C.report(root, [1, 2, 3], THRESHOLDS)
            self.assertEqual((out["blocks_completed"], [x["status"] for x in out["not_completed"]]), (1, ["incomplete", "not_run"]))
            self.assertEqual(out["pooled"]["workshop_use_rate"], 0.5)
            block = out["blocks"][0]
            self.assertEqual(sorted(block["I"]), sorted(C.EXECUTION_FIELDS))
            self.assertEqual((block["I"]["exchange_events"][0]["champions"], block["N"]["workshop_units_granted"]), (1, 0))
            text = json.dumps(out)
            for outcome in ("e1_self", "e1_hub", "reuse", "completed_internal", "cross_org", "staff_reusers", "backlog_internal"):
                self.assertNotIn(outcome, text)

    def test_analysis_requires_exactly_one_frozen_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "research").mkdir()
            with self.assertRaises(SystemExit):
                A.analyse(Path(tmp))


if __name__ == "__main__":
    unittest.main()
