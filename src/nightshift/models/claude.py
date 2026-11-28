"""Claude engine: Opus 5.5 plans with tools; Haiku 5.5 is the quarantined reader of untrusted text.

API details that matter here (Claude Opus 5.5):
* Thinking is always on — tuned with output_config.effort; display "summarized" feeds the dashboard's
  "why" panel.
* Forced tool_choice (any/tool) is rejected — we use auto + strict tools and steer from the prompt.
* All tool results of one turn go back in ONE user message (handled by the planner loop).
* Server-side refusal fallbacks are on (beta server-side-fallback-2026-07-01, fallbacks="default").
* Top-level cache_control caches the stable prefix (system prompt + tools) across turns.
"""
from __future__ import annotations

import json
import time

import anthropic

from ..firewall.schemas import EXTRACTOR_SYSTEM
from .base import CostMeter, SchemaError, Usage, clamp_lengths, validate

FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _usage(model: str, u, seconds: float) -> Usage:
    return Usage(model, getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0,
                 getattr(u, "cache_read_input_tokens", 0) or 0, getattr(u, "cache_creation_input_tokens", 0) or 0,
                 seconds)


class ClaudeEngine:
    name = "claude"
    plans_with_tools = True

    def __init__(self, cfg, meter: CostMeter):
        self.client = anthropic.AsyncAnthropic(max_retries=3, timeout=120.0)
        self.planner_model = cfg.planner_model
        self.extractor_model = cfg.extractor_model
        self.meter = meter
        self._fallbacks = True

    async def plan_turn(self, system: str, messages: list, tools: list[dict]):
        """One planner turn. Returns (response, usage). The caller owns the loop."""
        self.meter.check(self.planner_model)
        start = time.perf_counter()
        kwargs = dict(model=self.planner_model, max_tokens=16000, system=system, messages=messages,
                      tools=tools, thinking={"type": "adaptive", "display": "summarized"},
                      output_config={"effort": "high"}, cache_control={"type": "ephemeral"})
        try:
            if self._fallbacks:
                response = await self.client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                response = await self.client.beta.messages.create(**kwargs)
        except anthropic.BadRequestError as exc:
            if self._fallbacks and "fallback" in str(exc).lower():
                self._fallbacks = False  # account or platform without server-side fallbacks
                response = await self.client.beta.messages.create(**kwargs)
            else:
                raise
        usage = _usage(self.planner_model, response.usage, time.perf_counter() - start)
        self.meter.add(usage)
        return response, usage

    async def extract(self, kind: str, text: str, schema: dict) -> tuple[dict, Usage]:
        self.meter.check(self.extractor_model)
        start = time.perf_counter()
        response = await self.client.messages.create(
            model=self.extractor_model, max_tokens=4000, system=EXTRACTOR_SYSTEM,
            messages=[{"role": "user", "content": f"<untrusted_document kind=\"{kind}\">\n{text}\n</untrusted_document>"}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}})
        usage = _usage(self.extractor_model, response.usage, time.perf_counter() - start)
        self.meter.add(usage)
        if response.stop_reason == "refusal":
            raise SchemaError("extractor refused this document")
        text_out = next((b.text for b in response.content if b.type == "text"), "")
        data = clamp_lengths(schema, json.loads(text_out))
        validate(schema, data)
        return data, usage

    async def choose(self, brief: dict, options: list[dict]) -> tuple[dict, Usage]:
        raise NotImplementedError("Claude plans with tools; choose() is the offline path")

    async def aclose(self) -> None:
        await self.client.close()
