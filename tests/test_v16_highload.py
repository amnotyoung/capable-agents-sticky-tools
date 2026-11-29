"""Self-contained unit tests for the v0.16 high-workload (L2=1.5, Variant E, N vs I) design."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_champ_mas.autonomy_v12 import Society as V12Society  # noqa: E402
from ai_champ_mas.autonomy_v12_schema import plan_schema  # noqa: E402
from ai_champ_mas.provider import canonical, digest, ProviderError  # noqa: E402
from ai_champ_mas_v16 import runner  # noqa: E402
from ai_champ_mas_v16.society import Society, ARMS, DEMAND_TEXT_L2  # noqa: E402
import analyze_v16  # noqa: E402


def empty_val(schema):
    t = schema.get("type")
    if isinstance(t, list):
        return None if "null" in t else ""
    if t == "string":
        return schema["enum"][0] if "enum" in schema else ""
    if t == "boolean":
        return False
    if t == "integer":
        return 0
    if t == "array":
        return []
    if t == "object":
        return {k: empty_val(v) for k, v in schema["properties"].items()}
    return None


SCHEMA = plan_schema(True)
WAIT_STEP = empty_val(SCHEMA["properties"]["plan"]["items"])
WAIT_STEP["operation"] = "wait"
WAIT_PLAN = empty_val(SCHEMA)
WAIT_PLAN["plan"] = [WAIT_STEP]


class WaitClient:
    is_live = False
    calls = 0
    usage = {"input_tokens": 0, "output_tokens": 0}

    def complete(self, system, observation, schema, metadata):
        self.calls += 1
        return deepcopy(WAIT_PLAN)


class RecordingWaitClient(WaitClient):
    def __init__(self):
        self.records = []

    def complete(self, system, observation, schema, metadata):
        value = super().complete(system, observation, schema, metadata)
        self.records.append(
            {
                "record_type": "result",
                "metadata": metadata,
                "parsed": value,
                "request": {
                    "input": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": canonical(observation)},
                    ],
                    "text": {"format": {"schema": schema}},
                },
            }
        )
        return value


class V16Tests(unittest.TestCase):
    def test_pre_branch_matches_v12_variant_E_exactly(self):
        cfg16 = runner.expected_config(4501)
        cfg12 = json.loads((ROOT / "configs/autonomy_v12_E_seed4101.json").read_text())
        cfg12.update(seed=4501, task_rotation=0)
        w16, w12 = Society(cfg16), V12Society(cfg12)
        for _ in range(2):
            w16.step(WaitClient(), "shared")
            w12.step(WaitClient(), "shared")
        s16, s12 = w16.snapshot(), w12.snapshot()
        s16.pop("arm_label", None)
        s16["config"] = s12["config"]
        self.assertEqual(digest(s16), digest(s12))

    def test_post_arrivals_series_uniqueness_and_worst_case_observation_bound(self):
        cfg = runner.expected_config(4501)
        w = Society(cfg)
        for _ in range(2):
            w.step(WaitClient(), "shared")
        arms = {a: w.branch_arm(a) for a in ARMS}
        self.assertEqual(arms["N"].components, [])
        self.assertIn("training", arms["I"].components)
        self.assertIn("lab", arms["I"].components)

        max_chars = 0
        for r in range(48):
            arms["I"].step(WaitClient(), "I")
            if r in (0, 23, 47):
                for aid in arms["I"].agents:
                    obs = arms["I"].observe(aid)
                    chars = len(canonical(obs))
                    max_chars = max(max_chars, chars)
                    self.assertLess(chars, cfg["max_observation_chars"])
                    self.assertEqual(obs["resources"]["future_demand"], DEMAND_TEXT_L2)
                    self.assertEqual(obs["readiness"]["resources"]["future_demand"], DEMAND_TEXT_L2)
                    for row in obs["organization_workloads"]:
                        self.assertEqual(row["expected_new_requests_per_period"], 6)
                    for row in obs["planning_context"]["demand_forecast"]:
                        self.assertEqual(sum(row["new_requests_by_family"].values()), 48)

        post_jobs = [j for j in arms["I"].jobs.values() if j["created"] >= arms["I"].post_start]
        self.assertEqual(len(post_jobs), 864)  # 3 orgs * 6 jobs * 48 periods
        series_keys = [(j["series_id"], j["series_revision"]) for j in arms["I"].jobs.values()]
        self.assertEqual(len(series_keys), len(set(series_keys)))
        self.assertLess(max_chars, 40000)

    def test_execute_strict_replay_and_recorded_timeout_replay(self):
        cfg = {**runner.expected_config(4501), "post_rounds": 3}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            rec = RecordingWaitClient()
            with patch.object(runner, "validate_config", lambda c: c):
                res = runner.execute(cfg, out, rec, progress=None)
                (out / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in rec.records) + "\n")
                rep = runner.replay(out, Path(tmp) / "replay")
                self.assertEqual(rep["final_state_hashes"], res["final_state_hashes"])
                rep2 = runner.replay_with_recorded_timeouts(out, Path(tmp) / "replay-rt")
                self.assertEqual(rep2["final_state_hashes"], res["final_state_hashes"])

    def test_analysis_and_resume_folder_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx, seed in enumerate(range(4501, 4509)):
                suffix = "-resume1" if idx == 0 else ""
                if idx == 0:
                    old = root / f"runs/autonomy-v16-seed{seed}"
                    old.mkdir(parents=True)
                    (old / "manifest.json").write_text(json.dumps({"status": "incomplete"}))
                folder = root / f"runs/autonomy-v16-seed{seed}{suffix}"
                for arm, bonus in [("N", 0), ("I", 5)]:
                    (folder / arm).mkdir(parents=True)
                    evs = [{"id": "e0", "kind": "service_request_arrived", "round": 50}]
                    for c in range(10 + bonus):
                        evs.append(
                            {
                                "id": f"c{c}",
                                "kind": "service_result",
                                "round": 15,
                                "actor": "org0-s0",
                                "correct": True,
                                "method": "run_artifact" if bonus else "submit",
                                "contributors": ["mentor-0"] if bonus else ["org0-s0"],
                            }
                        )
                    (folder / arm / "events.jsonl").write_text("\n".join(json.dumps(e) for e in evs) + "\n")
                (folder / "manifest.json").write_text(
                    json.dumps({"status": "completed", "nominees": ["org0-s0", "org1-s0", "org2-s0"]})
                )
            res = analyze_v16.analyse(root)
            self.assertEqual(res["blocks_analysed"], 8)
            self.assertTrue(res["primary_P1"]["reject_at_0.05"])
            self.assertAlmostEqual(res["primary_P1"]["p_two_sided"], 2 / 256)
            self.assertEqual(res["primary_P1"]["prespecified_reading"], analyze_v16.PRESPECIFIED_READINGS["I_gt_N"])
            self.assertEqual([r["id"] for r in res["secondary_Holm"]], ["S1", "S2", "S3", "S4"])
            s_by_id = {r["id"]: r for r in res["secondary_Holm"]}
            self.assertTrue(s_by_id["S1"]["holm_reject"])
            self.assertTrue(s_by_id["S2"]["holm_reject"])
            self.assertTrue(s_by_id["S3"]["holm_reject"])
            # Non-nominees had zero reuse in both arms -> S4 tied at 0, not rejected
            self.assertFalse(s_by_id["S4"]["holm_reject"])
            self.assertEqual(s_by_id["S4"]["ties"], 8)
            d1 = res["prespecified_descriptives"]["D1_training_payback_mean_trajectory"]
            self.assertEqual(d1["sustained_catchup_post_period_ge9"], 9)
            self.assertEqual(res["prespecified_descriptives"]["D1_blocks_reaching_sustained_payback_by_48"], 8)
            self.assertIn("D2_open_backlog_end", res["prespecified_descriptives"])

    def test_v12_provenance_unchanged(self):
        from ai_champ_mas.runner import provenance
        self.assertFalse(any(p.startswith("ai_champ_mas_v16") for p in provenance()["source_hashes"]))


if __name__ == "__main__":
    unittest.main()
