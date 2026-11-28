"""Offline engine: a local model through Ollama's native /api/chat.

Pitfalls handled (all seen in practice):
* The default context is 4096 tokens and longer prompts are truncated SILENTLY — so num_ctx is set on
  every call and prompt_eval_count is checked against it. (The OpenAI-compatible /v1 endpoint cannot set
  num_ctx, which is why we use the native API.)
* `format` (JSON schema) and `tools` must not be sent together — we only use `format`.
* Small models sometimes wrap JSON in code fences — parsed loosely, then validated strictly.
"""
from __future__ import annotations

import json
import time

import httpx

from ..firewall.schemas import EXTRACTOR_SYSTEM
from .base import CostMeter, SchemaError, Usage, clamp_lengths, parse_json_loose, validate

NUM_CTX = 8192

CHOOSER_SYSTEM = """You are the on-call engineer's decision step inside NIGHTSHIFT.
You receive an incident brief built by code from trusted measurements, and a numbered list of options that policy allows right now.
Pick the single best option. Prefer the least invasive option that fixes the validated cause. If no option fits the evidence, pick the escalate option.
Respond with JSON only: {"choice": <option number>, "rationale": "<one sentence>"}"""

CHOICE_SCHEMA = {"type": "object", "properties": {
    "choice": {"type": "integer"}, "rationale": {"type": "string", "maxLength": 300}},
    "required": ["choice", "rationale"], "additionalProperties": False}


class OllamaEngine:
    name = "ollama"
    plans_with_tools = False

    def __init__(self, cfg, meter: CostMeter):
        self.url = cfg.ollama_url.rstrip("/")
        self.model = cfg.ollama_model
        self.planner_model = self.extractor_model = f"ollama/{self.model}"
        self.meter = meter
        self.http = httpx.AsyncClient(timeout=180.0)

    async def _chat(self, system: str, user: str, schema: dict) -> tuple[dict, Usage]:
        start = time.perf_counter()
        body = {"model": self.model, "stream": False, "format": schema, "keep_alive": -1,
                "options": {"temperature": 0, "seed": 7, "num_ctx": NUM_CTX},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        last_error = None
        for attempt in range(2):
            r = await self.http.post(f"{self.url}/api/chat", json=body)
            r.raise_for_status()
            out = r.json()
            usage = Usage(self.planner_model, out.get("prompt_eval_count", 0), out.get("eval_count", 0),
                          seconds=time.perf_counter() - start)
            self.meter.add(usage)
            if usage.input_tokens >= NUM_CTX - 64:
                raise SchemaError(f"prompt hit the {NUM_CTX}-token context limit and may have been truncated")
            try:
                data = clamp_lengths(schema, parse_json_loose(out["message"]["content"]))
                validate(schema, data)
                return data, usage
            except (SchemaError, ValueError, KeyError) as exc:
                last_error = exc
                body["messages"].append({"role": "assistant", "content": out.get("message", {}).get("content", "")})
                body["messages"].append({"role": "user", "content": f"That was invalid ({exc}). Reply with JSON matching the schema only."})
        raise SchemaError(f"model output failed validation twice: {last_error}")

    async def extract(self, kind: str, text: str, schema: dict) -> tuple[dict, Usage]:
        user = (f"Schema:\n{json.dumps(schema)}\n\n<untrusted_document kind=\"{kind}\">\n{text}\n</untrusted_document>")
        return await self._chat(EXTRACTOR_SYSTEM, user, schema)

    async def choose(self, brief: dict, options: list[dict]) -> tuple[dict, Usage]:
        listing = "\n".join(f"{i}. {o['label']} (hypothesis: {o.get('hypothesis', '-')}, "
                            f"confidence {o.get('confidence_pct', 0)}%)" for i, o in enumerate(options))
        user = f"Incident brief:\n{json.dumps(brief, indent=1)}\n\nOptions:\n{listing}"
        data, usage = await self._chat(CHOOSER_SYSTEM, user, CHOICE_SCHEMA)
        if not 0 <= data["choice"] < len(options):
            raise SchemaError(f"choice {data['choice']} is not an option")
        return data, usage

    async def aclose(self) -> None:
        await self.http.aclose()
