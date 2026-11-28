"""Shared model types: usage accounting, spend caps, and a small JSON-schema validator."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

# USD per million tokens: (input, output, cache_read, cache_write)
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
}


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    seconds: float = 0.0

    @property
    def usd(self) -> float:
        p = PRICES.get(self.model)
        if not p:
            return 0.0  # local models cost nothing
        return round((self.input_tokens * p[0] + self.output_tokens * p[1] + self.cache_read_tokens * p[2]
                      + self.cache_write_tokens * p[3]) / 1_000_000, 6)

    def as_dict(self) -> dict:
        return {"model": self.model, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cache_read_tokens": self.cache_read_tokens, "cache_write_tokens": self.cache_write_tokens,
                "seconds": round(self.seconds, 2), "usd": self.usd}


@dataclass
class CostMeter:
    """Hard spend caps, checked BEFORE every model call. Daily spend persists across runs."""
    max_incident_usd: float
    max_day_usd: float
    ledger: Path | None = None
    incident_usd: float = 0.0
    calls: int = 0
    tokens: int = 0
    history: list[dict] = field(default_factory=list)

    def _day(self) -> dict:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if self.ledger and self.ledger.exists():
            data = json.loads(self.ledger.read_text())
            if data.get("day") == today:
                return data
        return {"day": today, "usd": 0.0}

    @property
    def day_usd(self) -> float:
        return self._day()["usd"]

    def start_incident(self) -> None:
        self.incident_usd = 0.0

    def check(self, model: str) -> None:
        if model not in PRICES:
            return
        if self.incident_usd >= self.max_incident_usd:
            raise BudgetExceeded(f"incident spend cap reached (${self.incident_usd:.2f} of ${self.max_incident_usd:.2f})")
        if self.day_usd >= self.max_day_usd:
            raise BudgetExceeded(f"daily spend cap reached (${self.day_usd:.2f} of ${self.max_day_usd:.2f})")

    def add(self, usage: Usage) -> None:
        self.calls += 1
        self.tokens += usage.input_tokens + usage.output_tokens + usage.cache_read_tokens
        self.incident_usd = round(self.incident_usd + usage.usd, 6)
        self.history.append(usage.as_dict())
        if self.ledger and usage.usd:
            day = self._day()
            day["usd"] = round(day["usd"] + usage.usd, 6)
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            self.ledger.write_text(json.dumps(day))


class SchemaError(ValueError):
    pass


def validate(schema: dict, data, path: str = "$") -> None:
    """Validate the subset of JSON Schema our fixed schemas use. Raises SchemaError."""
    t = schema.get("type")
    if t == "object":
        if not isinstance(data, dict):
            raise SchemaError(f"{path}: expected object")
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in data:
                raise SchemaError(f"{path}: missing {key}")
        if schema.get("additionalProperties") is False:
            extra = set(data) - set(props)
            if extra:
                raise SchemaError(f"{path}: unexpected keys {sorted(extra)}")
        for key, sub in props.items():
            if key in data:
                validate(sub, data[key], f"{path}.{key}")
    elif t == "array":
        if not isinstance(data, list):
            raise SchemaError(f"{path}: expected array")
        for i, item in enumerate(data):
            validate(schema.get("items", {}), item, f"{path}[{i}]")
    elif t == "string":
        if not isinstance(data, str):
            raise SchemaError(f"{path}: expected string")
        if "enum" in schema and data not in schema["enum"]:
            raise SchemaError(f"{path}: {data!r} not in enum")
        if "maxLength" in schema and len(data) > schema["maxLength"]:
            raise SchemaError(f"{path}: longer than {schema['maxLength']}")
    elif t == "boolean":
        if not isinstance(data, bool):
            raise SchemaError(f"{path}: expected boolean")
    elif t == "integer":
        if not isinstance(data, int) or isinstance(data, bool):
            raise SchemaError(f"{path}: expected integer")
        if "enum" in schema and data not in schema["enum"]:
            raise SchemaError(f"{path}: {data!r} not in enum")


def clamp_lengths(schema: dict, data):
    """Length limits are a safety cap, not a reason to discard a whole extraction: truncate over-long
    strings (structured output does not always enforce maxLength). Types and enums are still validated."""
    t = schema.get("type")
    if t == "object" and isinstance(data, dict):
        return {k: clamp_lengths(schema.get("properties", {}).get(k, {}), v) for k, v in data.items()}
    if t == "array" and isinstance(data, list):
        return [clamp_lengths(schema.get("items", {}), v) for v in data[:20]]
    if t == "string" and isinstance(data, str) and "maxLength" in schema and len(data) > schema["maxLength"]:
        return data[: schema["maxLength"] - 1] + "…"
    return data


def parse_json_loose(text: str):
    """Parse model JSON output, tolerating code fences (small local models add them)."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise SchemaError("no JSON object in model output")
    return json.loads(text[start:end + 1])
