"""Audited Responses API adapter. No retries, fallback model or mock run mode."""

import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.request

from .schema import validate


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def save_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def append_json(path, value):
    with Path(path).open("a", encoding="utf-8") as handle:
        handle.write(canonical(value) + "\n")
        handle.flush()


def load_key(path=Path(".env")):
    """Read only OPENAI_API_KEY; never execute shell syntax or export other values."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        return key
    if path.exists():
        for line in path.read_text().splitlines():
            name, separator, value = line.strip().partition("=")
            if separator and name == "OPENAI_API_KEY":
                return value.strip().strip("\"'")
    return ""


class ProviderError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderError("Unexpected API redirect; request stopped")


class OpenAIClient:
    is_live = True

    def __init__(self, config, path, key):
        if not key:
            raise ProviderError("OPENAI_API_KEY is not configured; no request sent")
        self.config, self.path, self.key = config, Path(path), key
        self.calls = 0
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self.opener = urllib.request.build_opener(NoRedirect)

    def complete(self, system, observation, schema, metadata):
        if self.calls >= self.config["max_calls"]:
            raise ProviderError("Call cap reached; pair is incomplete")
        body = {"model": self.config["model"], "store": False,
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
        # Persist before sending so a timeout/interruption remains auditable.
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
                          returned_model=result.get("model"), usage=usage,
                          output_text=output_text, seconds=round(time.monotonic() - started, 3))
            if result.get("status") != "completed" or any(p.get("type") == "refusal" for p in parts):
                raise ProviderError("API response incomplete or refused; no behavioral fallback")
            output = json.loads(output_text)
            validate(output, schema)
            record["parsed"] = output
        except urllib.error.HTTPError as error:
            record.update(status="http_error", http_status=error.code)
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
            category = " (" + record["error_code"] + ")" if record.get("error_code") else ""
            raise ProviderError(f"API HTTP {error.code}{category}; pair is incomplete") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            record["status"] = "transport_error"
            raise ProviderError("API transport failure; pair is incomplete") from None
        except (ValueError, KeyError, TypeError):
            record["status"] = "invalid_response"
            raise ProviderError("API response could not be validated; pair is incomplete") from None
        finally:
            append_json(self.path, {**record, "record_type": "result"})
        return output


class ReplayClient:
    """Only replays already recorded model answers and checks exact input equality."""
    is_live = False

    def __init__(self, path):
        records = [json.loads(line) for line in Path(path).read_text().splitlines()]
        self.records = [r for r in records if r.get("record_type") == "result" and "parsed" in r]
        self.calls = 0
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def complete(self, system, observation, schema, metadata):
        if self.calls >= len(self.records):
            raise ProviderError("Replay exhausted")
        record = self.records[self.calls]
        self.calls += 1
        if (record["metadata"] != metadata or record["request"]["input"] != [
                {"role": "system", "content": system},
                {"role": "user", "content": canonical(observation)}]
                or record["request"]["text"]["format"]["schema"] != schema):
            raise ProviderError("Replay request mismatch")
        if "parsed" not in record:
            raise ProviderError("Cannot replay an unsuccessful call")
        validate(record["parsed"], schema)
        return record["parsed"]
