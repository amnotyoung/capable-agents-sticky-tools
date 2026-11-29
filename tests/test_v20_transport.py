"""Unit tests for the v2.0 Flex transport and ledger. Every provider response is simulated."""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_champ_mas.provider import ProviderError  # noqa: E402
from ai_champ_mas_v20.transport import (  # noqa: E402
    FLEX_INPUT_BOUND, FLEX_OUTPUT, FlexBudget, FlexClient, FlexPrefixThenLive, flex_bound,
)

SCHEMA = {"type": "object", "additionalProperties": False, "properties": {"reply": {"type": "string"}},
          "required": ["reply"]}
CONFIG = {"model": "gpt-6-luna", "reasoning_effort": "medium", "max_output_tokens": 256, "max_input_chars": 100000,
          "max_calls": 1, "timeout_seconds": 180, "transport_concurrency": 1, "flex_timeout_seconds": 600,
          "flex_429_max_retries": 2, "flex_429_backoff_seconds": [0, 0]}


def request(actor="org0-s0"):
    return ("system", {"question": "q"}, SCHEMA, {"arm": "I", "round": 3, "actor": actor, "kind": "decision", "phase": 0})


def success(model="gpt-6-luna", tier="flex"):
    return {"status": "completed", "id": "resp_1", "model": model, "service_tier": tier,
            "usage": {"input_tokens": 1000, "output_tokens": 100},
            "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps({"reply": "ok"})}]}]}


def http_error(code, error_code=None):
    body = json.dumps({"error": {"code": error_code, "type": error_code, "message": "m"}}).encode()
    return urllib.error.HTTPError("https://api.openai.com/v1/responses", code, "error", {}, io.BytesIO(body))


class ScriptedOpener:
    def __init__(self, outcomes):
        self.outcomes, self.requests = list(outcomes), []

    def open(self, request, timeout):
        self.requests.append((json.loads(request.data), timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return io.BytesIO(json.dumps(outcome).encode())


def transport(folder, outcomes, source=None, **changes):
    opener = ScriptedOpener(outcomes)

    class Client(FlexClient):
        def __init__(self, *args):
            super().__init__(*args)
            self.opener = opener

    budget = FlexBudget(Path(folder) / "ledger.sqlite", cap=1.0, attempt_cap=100)
    client = FlexPrefixThenLive(source, Path(folder) / "out", {**CONFIG, **changes}, "key", budget=budget)
    client.client_class = Client
    (Path(folder) / "out").mkdir(exist_ok=True)
    return client, budget, opener


class FlexTransportTests(unittest.TestCase):
    def test_requests_use_the_flex_tier_and_the_longer_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, budget, opener = transport(tmp, [success()])
            self.assertEqual(client.complete(*request()), {"reply": "ok"})
            body, timeout = opener.requests[0]
            self.assertEqual((body["service_tier"], body["model"], timeout), ("flex", "gpt-6-luna", 600))
            self.assertEqual(client.transport["service_tier"], "flex")
            status = budget.status()
            self.assertEqual((status["attempts"], status["unknown_or_inflight_attempts"]), (1, 0))
            self.assertAlmostEqual(status["conservative_usd"], (1000 * FLEX_INPUT_BOUND + 100 * FLEX_OUTPUT) / 1e6)

    def test_unbilled_capacity_429_is_retried_outside_the_ledger_and_the_call_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, budget, opener = transport(tmp, [http_error(429, "resource_unavailable"), http_error(429), success()])
            self.assertEqual(client.complete(*request()), {"reply": "ok"})  # max_calls is 1
            self.assertEqual((client.unbilled, client.calls, len(opener.requests)), (2, 3, 3))
            self.assertEqual(budget.status()["attempts"], 1)
            records = [json.loads(x) for x in (Path(tmp) / "out/calls.jsonl").read_text().splitlines()]
            results = [r for r in records if r.get("record_type") == "result"]
            self.assertEqual([bool(r.get("unbilled_flex_unavailable")) for r in results], [True, True, False])
            self.assertEqual(results[-1]["returned_service_tier"], "flex")

    def test_capacity_retries_end_in_a_resumable_stop_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, budget, opener = transport(tmp, [http_error(429)] * 3)
            with self.assertRaises(ProviderError) as caught:
                client.complete(*request())
            self.assertIn("Flex capacity unavailable", str(caught.exception))
            self.assertEqual((len(opener.requests), budget.status()["attempts"]), (3, 0))
            self.assertTrue(all(body["service_tier"] == "flex" for body, _ in opener.requests))

    def test_quota_429_stops_at_once_and_keeps_its_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, budget, opener = transport(tmp, [http_error(429, "insufficient_quota"), success()])
            with self.assertRaises(ProviderError) as caught:
                client.complete(*request())
            self.assertIn("API HTTP 429 (insufficient_quota)", str(caught.exception))
            self.assertEqual((len(opener.requests), client.unbilled), (1, 0))
            self.assertEqual(budget.status()["unknown_or_inflight_attempts"], 1)

    def test_an_unexpected_model_or_tier_stops_the_run(self):
        for response in (success(tier="default"), success(model="gpt-6-luna-next")):
            with tempfile.TemporaryDirectory() as tmp:
                client, budget, opener = transport(tmp, [response, success()])
                with self.assertRaises(ProviderError) as caught:
                    client.complete(*request())
                self.assertIn("unexpected model or service tier", str(caught.exception))
                self.assertEqual(len(opener.requests), 1)
                self.assertEqual(budget.status()["unknown_or_inflight_attempts"], 0)  # billed usage is settled

    def test_transport_failures_keep_the_inherited_retry_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            failures = [urllib.error.URLError("down")] * 3
            client, budget, opener = transport(tmp, failures + [success()], max_calls=10)
            with unittest.mock.patch("ai_champ_mas_v20.transport.time.sleep"):
                with self.assertRaises(ProviderError) as caught:
                    client.complete(*request())
            self.assertIn("API transport failure", str(caught.exception))
            self.assertEqual(len(opener.requests), 3)

    def test_a_resumed_run_does_not_count_unbilled_attempts_against_the_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, _, _ = transport(tmp, [http_error(429), http_error(429), http_error(429)])
            with self.assertRaises(ProviderError):
                first.complete(*request())
            out = Path(tmp) / "out"
            (out / "manifest.json").write_text(json.dumps({"calls": first.calls, "status": "incomplete"}))
            again, budget, opener = transport(Path(tmp) / "second", [success()], source=out)
            self.assertEqual((again.unbilled, again.calls), (3, 3))
            self.assertEqual(again.prior_request_stats, {})
            self.assertEqual(again.complete(*request()), {"reply": "ok"})  # max_calls is still 1
            self.assertEqual(budget.status()["attempts"], 1)


class FlexBudgetTests(unittest.TestCase):
    def test_bounds_use_flex_prices_and_release_frees_the_attempt(self):
        self.assertAlmostEqual(flex_bound(100_000, 100_000), (FLEX_INPUT_BOUND + FLEX_OUTPUT) / 10)
        self.assertAlmostEqual(flex_bound(300_000, 0), 2 * 300_000 * FLEX_INPUT_BOUND / 1e6)
        with tempfile.TemporaryDirectory() as tmp:
            budget = FlexBudget(Path(tmp) / "ledger.sqlite", cap=0.01, attempt_cap=2)
            budget.reserve("a", request(), 256)
            budget.reserve("b", request(), 256)
            with self.assertRaises(ProviderError):
                budget.reserve("c", request(), 256)
            budget.release("b")
            budget.reserve("c", request(), 256)
            budget.settle("a", [{"record_type": "result", "usage": {"input_tokens": 10, "output_tokens": 10}}])
            budget.release("a")  # settled attempts were billed and stay in the ledger
            self.assertEqual(budget.status()["attempts"], 2)
            with self.assertRaises(ProviderError):
                FlexBudget(Path(tmp) / "ledger.sqlite", cap=5.0, attempt_cap=2)


if __name__ == "__main__":
    unittest.main()
