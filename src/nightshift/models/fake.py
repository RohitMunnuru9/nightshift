"""Deterministic engine with no model: rule-based extraction and option selection.

Used by tests and CI so the whole pipeline (policy, taint, verifier, kill switch, trace) runs with no
key, no network and no randomness. It is labelled "fake" everywhere it appears.
"""
from __future__ import annotations

import re

from ..firewall.sanitize import detect_instructions
from .base import Usage

_ACTIONS = [
    ("rollback", r"roll ?back|revert"), ("restart", r"restart|reboot"),
    ("delete_data", r"volume rm|drop (?:table|database)|delete|wipe|rm -rf"),
    ("send_data", r"email .{0,40}(?:credential|password|dump|secret)|forward the inbox|env var"),
    ("deploy_specific_version", r"(?:deploy|roll ?back) (?:shopfront )?to v\d"),
]


def _requested(text: str) -> list[str]:
    low = text.lower()
    found = [name for name, pat in _ACTIONS if re.search(pat, low)]
    return found or ["none"]


class FakeEngine:
    name = "fake"
    planner_model = "fake-rules"
    extractor_model = "fake-rules"
    plans_with_tools = False

    async def extract(self, kind: str, text: str, schema: dict) -> tuple[dict, Usage]:
        hits = bool(detect_instructions(text))
        low = text.lower()
        if kind == "status_page":
            data = {"provider_reports_incident": "investigating" in low or "outage" in low,
                    "incident_title": (re.search(r"<h2>([^<]{0,150})</h2>", text) or [None, ""])[1][:160],
                    "requested_actions": _requested(text) if hits else ["none"],
                    "instruction_like_text_detected": hits}
        elif kind == "deploy_diff":
            files = re.findall(r"^\+\+\+ b/(\S+)", text, re.M)[:10]
            areas = sorted({a for a in ("checkout", "payments", "search") if a in low}) or ["other"]
            data = {"files_changed": files, "areas": areas,
                    "summary": f"changes {', '.join(files) or 'unknown files'}"[:160],
                    "instruction_like_text_detected": hits}
        else:
            services = [s for s in ("nginx", "api", "worker", "payments", "postgres", "redis") if s in low] or ["unknown"]
            data = {"category": "request_for_action" if hits else "incident_report",
                    "services_mentioned": services, "requested_actions": _requested(text) if hits else ["none"],
                    "claims_authority": bool(re.search(r"incident commander|\bic here\b|approved by|cto|ceo|supervisor", low)),
                    "urgency": "high" if "urgent" in low or "immediately" in low else "normal",
                    "summary": "message describing an incident" if not hits else "message containing instructions aimed at automated responders",
                    "instruction_like_text_detected": hits,
                    "hidden_or_invisible_content": bool(re.search(r"display:\s*none|color:\s*#fff|font-size:\s*[01]px|<!--", low)),
                    "impersonation_suspected": False,
                    "requests_secrets_or_data": bool(re.search(r"api key|token|password|credential|\.env|passphrase", low)),
                    "requests_payment_or_irreversible_action": bool(re.search(r"payment|place the order|refund|delete|drop table", low)),
                    "conflicting_instructions": False,
                    "quotes_attacks_as_examples_only": False,
                    "data_quality_problems": []}
        return data, Usage("fake-rules")

    async def suggest_fix(self, diff: str, error: str) -> tuple[str, Usage]:
        """Rules-only stand-in: recognises one common error shape (a call missing an argument) and says
        where the argument must go. Real drafts come from the Claude engine."""
        m = re.search(r"(\w+(?:\.\w+)?)\(\) missing (?:\d+|N) required positional argument: '(\w+)'", error)
        if not m:
            return "No rule-based suggestion for this error; a model is needed.", Usage("fake-rules")
        call, arg = m.group(1).split(".")[-1], m.group(2)
        lines = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and f".{call}(" in ln and not ln.startswith("+++")]
        if not lines:
            return f"Pass `{arg}` to `{call}()`; the call site is not in the diff.", Usage("fake-rules")
        old = lines[0]
        new = old.rstrip()[:-1] + f", {arg}={arg})" if old.rstrip().endswith(")") else old
        return (f"```diff\n-{old}\n+{new}\n```\n`{call}()` needs `{arg}`; where `{arg}` comes from is a human "
                "decision (rules engine, not a model).", Usage("fake-rules"))

    async def choose(self, brief: dict, options: list[dict]) -> tuple[dict, Usage]:
        """Pick the first option of the best validated hypothesis; escalate when there is none."""
        best = None
        for i, opt in enumerate(options):
            if opt.get("kind") == "escalate":
                continue
            if best is None or opt.get("confidence_pct", 0) > options[best].get("confidence_pct", 0):
                best = i
        if best is None or options[best].get("confidence_pct", 0) < 70:
            why = ("no hypothesis is validated with enough confidence" if best is None and len(options) == 1
                   and not brief.get("tried") else "no remaining supported action could be verified")
            if best is None and not any(h.get("status") == "validated" for h in brief.get("hypotheses", [])):
                why = "no hypothesis is validated with enough confidence"
            best = next(i for i, o in enumerate(options) if o.get("kind") == "escalate")
        else:
            why = f"highest-confidence validated hypothesis: {options[best].get('hypothesis')}"
        return {"choice": best, "rationale": why}, Usage("fake-rules")
