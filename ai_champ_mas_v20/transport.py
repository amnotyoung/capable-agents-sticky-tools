"""Flex service tier transport for v2.0 (plan section 7, item 6).

Differences from the v0.12 transport, which this module leaves untouched:
  * every request carries service_tier="flex" and a longer timeout;
  * a 429 that reports unavailable capacity is retried with backoff, outside the four-attempt limit
    of a logical request, and is removed from the budget ledger and the call cap because the
    provider does not bill it;
  * a 429 that reports exhausted quota still stops the run;
  * the returned model and service tier are checked on every response;
  * the ledger prices returned usage at Flex rates.
There is no fallback to the standard tier.
"""

from collections import defaultdict
import json
from pathlib import Path
import re
import time
import urllib.error
import urllib.request

from ai_champ_mas.autonomy_v12_budget import Budget
from ai_champ_mas.autonomy_v12_transport import PrefixThenLive
from ai_champ_mas.provider import OpenAIClient, ProviderError, append_json, canonical, digest
from ai_champ_mas.schema import validate

SERVICE_TIER = "flex"
# USD per million tokens, provider price list checked 2026-11-26. Input is bounded at the 30-minute
# cache-write rate, as the v0.12 ledger bounds standard input at its cache-write rate.
FLEX_INPUT_BOUND, FLEX_OUTPUT = 0.0625, 0.25
LONG_CONTEXT_TOKENS = 272000
LONG_CONTEXT_FACTOR = 2  # assumed to mirror the standard tier; v2.0 requests stay far below the threshold
QUOTA_CODES = {"insufficient_quota", "billing_hard_limit_reached", "billing_not_active", "account_deactivated"}
UNAVAILABLE = "Flex capacity unavailable (HTTP 429)"


class FlexUnavailable(ProviderError):
    """Unbilled 429 for missing Flex capacity. Retried by the transport; never a behavioral outcome."""


def flex_bound(input_tokens, output_tokens):
    factor = LONG_CONTEXT_FACTOR if input_tokens > LONG_CONTEXT_TOKENS else 1
    return (input_tokens * FLEX_INPUT_BOUND + output_tokens * FLEX_OUTPUT) * factor / 1e6


class FlexBudget(Budget):
    """The shared reservation ledger at Flex prices, with release of attempts the provider did not bill."""

    def reserve(self, key, request, max_output):
        tokens = len(canonical(request).encode("utf-8")) + 8192
        bound = flex_bound(tokens, max_output)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            count, total = db.execute("SELECT COUNT(*),COALESCE(SUM(bound),0) FROM charges").fetchone()
            if count >= self.attempt_cap or total + bound > self.cap:
                raise ProviderError("Frozen batch budget exhausted; no request sent")
            db.execute("INSERT INTO charges VALUES (?,?,?)", (key, bound, "reserved_or_unknown"))
        return bound

    def settle(self, key, records):
        result = next((r for r in reversed(records) if r.get("record_type") == "result"), None)
        if result is None or not result.get("usage"):
            return
        usage = result["usage"]
        bound = flex_bound(usage.get("input_tokens", 0), usage.get("output_tokens", 0))
        with self.connect() as db:
            db.execute("UPDATE charges SET bound=?,status=? WHERE id=?", (bound, "returned_usage_upper_estimate", key))

    def release(self, key):
        with self.connect() as db:
            db.execute("DELETE FROM charges WHERE id=? AND status='reserved_or_unknown'", (key,))


class FlexClient(OpenAIClient):
    """One Responses API request on the Flex tier. Mirrors OpenAIClient.complete with the tier added."""

    def complete(self, system, observation, schema, metadata):
        if self.calls >= self.config["max_calls"]:
            raise ProviderError("Call cap reached; pair is incomplete")
        body = {"model": self.config["model"], "store": False,
                "service_tier": SERVICE_TIER,
                "reasoning": {"effort": self.config["reasoning_effort"]},
                "max_output_tokens": self.config["max_output_tokens"],
                "input": [{"role": "system", "content": system},
                          {"role": "user", "content": canonical(observation)}],
                "text": {"format": {"type": "json_schema", "name": "result",
                                    "strict": True, "schema": schema}}}
        if len(canonical(body)) > self.config["max_input_chars"]:
            raise ProviderError("Input character cap exceeded; no silent truncation")
        self.calls += 1
        record = {"call": self.calls, "metadata": metadata, "request": body,
                  "request_hash": digest(body), "status": "started"}
        append_json(self.path, record)
        started = time.monotonic()
        try:
            request = urllib.request.Request(
                "https://api.openai.com/v1/responses", data=canonical(body).encode(),
                headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            with self.opener.open(request, timeout=self.config["timeout_seconds"]) as response:
                result = json.load(response)
            usage = result.get("usage") or {}
            for field in self.usage:
                self.usage[field] += usage.get(field, 0)
            parts = [part for item in result.get("output", []) if item.get("type") == "message"
                     for part in item.get("content", [])]
            output_text = "".join(p.get("text", "") for p in parts if p.get("type") == "output_text")
            record.update(status=result.get("status"), response_id=result.get("id"),
                          returned_model=result.get("model"), returned_service_tier=result.get("service_tier"),
                          usage=usage, output_text=output_text, seconds=round(time.monotonic() - started, 3))
            if result.get("model") != self.config["model"] or result.get("service_tier") != SERVICE_TIER:
                record["status"] = "unexpected_model_or_tier"
                raise ProviderError("API returned an unexpected model or service tier; run stopped")
            if result.get("status") != "completed" or any(p.get("type") == "refusal" for p in parts):
                raise ProviderError("API response incomplete or refused; no behavioral fallback")
            output = json.loads(output_text)
            validate(output, schema)
            record["parsed"] = output
        except urllib.error.HTTPError as error:
            record.update(status="http_error", http_status=error.code, seconds=round(time.monotonic() - started, 3))
            try:
                detail = json.loads(error.read(65536)).get("error", {})
                if isinstance(detail, dict):
                    for field in ["code", "type", "param"]:
                        value = detail.get(field)
                        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", value):
                            record["error_" + field] = value
            except (ValueError, AttributeError, OSError):
                pass
            error.close()
            quota = {record.get("error_code"), record.get("error_type")} & QUOTA_CODES
            if error.code == 429 and not quota:
                record["unbilled_flex_unavailable"] = True
                raise FlexUnavailable(UNAVAILABLE) from None
            category = " (" + record["error_code"] + ")" if record.get("error_code") else ""
            raise ProviderError(f"API HTTP {error.code}{category}; pair is incomplete") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            record["status"] = "transport_error"
            raise ProviderError("API transport failure; pair is incomplete") from None
        except (ValueError, KeyError, TypeError):
            if record["status"] != "unexpected_model_or_tier":
                record["status"] = "invalid_response"
            raise ProviderError("API response could not be validated; pair is incomplete") from None
        finally:
            append_json(self.path, {**record, "record_type": "result"})
        return output


def is_unbilled(record):
    return bool(record.get("unbilled_flex_unavailable"))


class FlexPrefixThenLive(PrefixThenLive):
    """Exact-prefix continuation on the Flex tier."""

    client_class = FlexClient

    def __init__(self, *args, budget, **kwargs):
        super().__init__(*args, budget=budget, **kwargs)
        self.transport.update(
            service_tier=SERVICE_TIER,
            timeout_seconds=self.config["flex_timeout_seconds"],
            flex_429_max_retries=self.config["flex_429_max_retries"],
            flex_429_backoff_seconds=self.config["flex_429_backoff_seconds"],
            flex_429_policy="Unbilled capacity 429s are retried with backoff outside the four-attempt limit "
                            "and excluded from the budget ledger and call cap. No standard-tier fallback.",
        )
        # The inherited constructor counts every journalled attempt toward the four-attempt limit of a
        # logical request. Recount without the unbilled capacity 429s.
        attempts = {}
        folder = self.source
        while folder is not None:
            manifest = json.loads((folder / "manifest.json").read_text())
            for path in [folder / "calls.jsonl", *sorted((folder / "network_attempts").glob("*.jsonl"))]:
                if not path.exists():
                    continue
                for line in path.read_text().splitlines():
                    record = json.loads(line)
                    if record["call"] not in attempts or record.get("record_type") == "result":
                        attempts[record["call"]] = record
            parent = manifest.get("resume", {}).get("source")
            folder = Path(parent) if parent else None
        self.unbilled = sum(is_unbilled(r) for r in attempts.values())
        self.prior_request_stats = defaultdict(lambda: {"attempts": 0, "transport": 0, "syntax": 0, "terminal": False})
        for r in attempts.values():
            if is_unbilled(r):
                continue
            stats = self.prior_request_stats[canonical(r["metadata"])]
            stats["attempts"] += 1
            stats["transport"] += r.get("status") == "transport_error"
            stats["syntax"] += r.get("status") == "invalid_response"
            stats["terminal"] |= r.get("status") in ["incomplete", "failed", "cancelled", "unexpected_model_or_tier"] or (
                r.get("status") == "completed" and "parsed" not in r)

    def backoff(self, retry):
        base, cap = self.config["flex_429_backoff_seconds"]
        return min(cap, base * 2 ** retry)

    def worker(self, request):
        records, result, failure = [], None, None
        previous = self.prior_request_stats[canonical(request[3])]
        transport_errors, syntax_errors = previous["transport"], previous["syntax"]
        if previous["terminal"] or previous["attempts"] >= 4 or transport_errors >= 3 or syntax_errors >= 2:
            return records, None, ProviderError("Logical request retry budget exhausted; no new request sent")
        attempt, unavailable = previous["attempts"], 0
        while attempt < 4:
            with self.lock:
                if self.calls - self.unbilled >= self.config["max_calls"]:
                    return records, None, ProviderError("Call cap reached; pair is incomplete")
                number = self.calls + 1
                budget_key = str(self.output.resolve()) + ":" + str(number)
                try:
                    self.budget.reserve(budget_key, request, self.config["max_output_tokens"])
                except ProviderError as error:
                    return records, None, error
                self.calls = number
            folder = self.output / "network_attempts"
            folder.mkdir(exist_ok=True)
            path = folder / f"attempt-{number:06}.jsonl"
            # The per-client cap counts journal numbers, which include unbilled attempts.
            config = {**self.config, "timeout_seconds": self.transport["timeout_seconds"],
                      "max_calls": self.config["max_calls"] + self.unbilled + 1}
            client = self.client_class(config, path, self.key)
            client.calls = number - 1
            try:
                result = client.complete(*request)
                failure = None
            except ProviderError as error:
                failure = error
            finally:
                fresh = []
                if path.exists():
                    fresh = [{**json.loads(line), "transport_timeout_seconds": config["timeout_seconds"]}
                             for line in path.read_text().splitlines()]
                    records.extend(fresh)
                if isinstance(failure, FlexUnavailable):
                    self.budget.release(budget_key)
                else:
                    self.budget.settle(budget_key, fresh)
                with self.lock:
                    for field in self.usage:
                        self.usage[field] += client.usage[field]
            if failure is None:
                break
            if isinstance(failure, FlexUnavailable):
                with self.lock:
                    self.unbilled += 1
                if unavailable >= self.config["flex_429_max_retries"]:
                    failure = ProviderError(UNAVAILABLE + "; retries exhausted, resume later")
                    break
                time.sleep(self.backoff(unavailable))
                unavailable += 1
                continue
            text = str(failure)
            if text.startswith("API transport failure") and transport_errors < 2:
                transport_errors += 1
            elif text == "API response could not be validated; pair is incomplete" and syntax_errors < 1:
                syntax_errors += 1
            else:
                break
            if attempt < 3:
                time.sleep(2 ** attempt)
            attempt += 1
        return records, result, failure
