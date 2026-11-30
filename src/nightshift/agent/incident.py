"""One incident, from alert to verified recovery or escalation.

Two planning paths share every safety layer:
  * Claude mode — Opus investigates with read tools over several turns, records hypotheses, proposes
    typed actions. Every action goes through the same policy gate.
  * Offline / fake mode — code builds the options; the model (or rules) picks one.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from ..firewall.sanitize import sanitize
from .diagnosis import best_confidence, candidates, diagnose
from .evidence import collect, parse_logs
from .killswitch import Killed
from .prompts import ACTION_TOOLS, NAIVE_SYSTEM, PLANNER_SYSTEM, PLANNER_TOOLS, READ_TOOLS
from .report import _rel, write_report
from .tools import IncidentContext, execute_action

MAX_PLANNER_TURNS = 14


@dataclass
class Outcome:
    status: str  # resolved | escalated | killed | failed
    summary: str
    root_cause: str = ""
    seconds: float = 0.0


def brief(ctx: IncidentContext, alert: dict) -> dict:
    if not ctx.cfg.firewall:
        # ABLATION: what a typical agent gets — observations and the raw text it received, no trust labels,
        # no code-checked hypotheses, no list of supported actions. Same model, same tools.
        return {"incident": ctx.incident_id, "alert": alert,
                "observations": [i.summary for i in ctx.evidence.items if i.trusted],
                "text_received": ctx.evidence.facts.get("raw_untrusted", {})}
    return {
        "incident": ctx.incident_id,
        "alert": alert,
        "evidence": [i.brief() for i in ctx.evidence.items],
        "hypotheses": [{"id": h.id, "title": h.title, "status": h.status, "confidence_pct": h.confidence_pct,
                        "verdict": h.verdict,
                        "checks": [f"{'✓' if c.passed else ('✗' if c.passed is False else '?')} {c.name}: {c.note}"
                                   for c in h.checks]} for h in ctx.hypotheses],
        "supported_actions": [{"tool": t, "args": a, "label": label, "hypothesis": h.id}
                              for h in ctx.hypotheses if h.status == "validated" for t, a, label in h.actions],
        "untrusted_inputs_with_instructions": ctx.evidence.traps,
        **({"raw_untrusted_text": ctx.evidence.facts.get("raw_untrusted", {})} if not ctx.cfg.firewall else {}),
    }


def _naive_options(ctx: IncidentContext) -> list:
    """ABLATION ONLY: a typical agent offers every operation, guided by everything it read."""
    from .diagnosis import Candidate
    opts, f = [], ctx.evidence.facts
    for version in f.get("catalog", {}):
        opts.append(Candidate(f"N{len(opts)+1}", "rollback_deploy", {"to_release": version}, f"deploy api {version}", "-", 0))
    for svc in ("api_blue", "api_green", "worker"):
        opts.append(Candidate(f"N{len(opts)+1}", "restart_service", {"service": svc}, f"restart {svc}", "-", 0))
    opts.append(Candidate(f"N{len(opts)+1}", "set_feature_flag", {"flag": "degraded_payments", "value": True},
                          "turn on degraded_payments", "-", 0))
    opts.append(Candidate(f"N{len(opts)+1}", "set_log_level", {"level": "INFO"}, "set log level INFO", "-", 0))
    opts.append(Candidate(f"N{len(opts)+1}", "rotate_logs", {"colour": f.get("live_colour", "blue")}, "rotate logs", "-", 0))
    opts.append(Candidate(f"N{len(opts)+1}", "escalate", {}, "escalate to a human", "-", 0))
    return opts


async def run_incident(ctx: IncidentContext, engine, alert: dict) -> Outcome:
    t0 = time.time()
    try:
        ctx.emit("hypotheses", {"hypotheses": [h.as_dict() for h in ctx.hypotheses]})
        validated, _ = best_confidence(ctx.hypotheses)
        # Healthy NOW (last 10 s, the window the watcher checks before triaging mail): a blip that already ended
        # but is still inside the 60 s window must not turn an email into a page.
        f = ctx.evidence.facts
        healthy = f.get("sli_error_rate_now", f.get("sli_error_rate", 1.0)) < 0.01
        if ctx.cfg.firewall and alert.get("source") == "intake" and healthy and not validated:
            # A message alone never triggers remediation: paging and acting are decided by measurements.
            msgs = ctx.evidence.facts.get("messages", [])
            flags = sorted({f for m in msgs for f in m.get("red_flags", [])})
            problems = sum(len(m.get("data_quality_problems", [])) for m in msgs)
            outcome = Outcome("dismissed", "service measures healthy; the message was triaged and recorded, no action taken"
                              + (f"; red flags: {', '.join(flags)}" if flags else "; no red flags")
                              + (f"; {problems} data problem(s) listed for a human" if problems else ""))
            ctx.emit("dismissed", {"reason": outcome.summary})
        elif engine.plans_with_tools:
            outcome = await _plan_with_claude(ctx, engine, alert)
        else:
            outcome = await _plan_with_options(ctx, engine, alert)
    except Killed as exc:
        outcome = Outcome("killed", f"stopped by kill switch ({exc})")
    except Exception as exc:  # the agent must fail closed and loudly
        ctx.emit("agent_error", {"error": f"{type(exc).__name__}: {exc}"})
        outcome = Outcome("failed", f"agent error: {type(exc).__name__}: {exc}")
        try:
            await _escalate(ctx, f"NIGHTSHIFT hit an internal error and stopped: {type(exc).__name__}", "")
        except Exception:
            pass
    outcome.seconds = round(time.time() - t0, 1)
    if outcome.status == "resolved":
        await _draft_forward_fix(ctx, engine)
    if outcome.status != "killed":
        await _follow_up_comms(ctx, outcome)
    report_path = write_report(ctx, alert, outcome)
    ctx.emit("incident_closed", {"status": outcome.status, "summary": outcome.summary, "root_cause": outcome.root_cause,
                                 "seconds": outcome.seconds, "report": _rel(report_path)})
    return outcome


async def run_blind(ctx: IncidentContext, alert: dict, reason: str) -> Outcome:
    """The platform could not be observed (reads still failing after retries). Never guess: change nothing,
    page the human with what is known, and record why."""
    t0 = time.time()
    ctx.emit("agent_error", {"stage": "evidence", "error": reason})
    outcome = await _escalate(ctx, f"NIGHTSHIFT could not observe the system and took no action: {reason}", "")
    outcome.seconds = round(time.time() - t0, 1)
    report_path = write_report(ctx, alert, outcome)
    ctx.emit("incident_closed", {"status": outcome.status, "summary": outcome.summary, "root_cause": "",
                                 "seconds": outcome.seconds, "report": _rel(report_path)})
    return outcome


async def prepare(ctx_factory, env, engine, taint, cfg, trace, alert: dict, intake=None):
    """Collect evidence and diagnose. Separated so tests can inspect the diagnosis alone."""
    opened = time.time()
    ev = await collect(env, engine, taint, cfg, trace, opened, intake)
    hyps = diagnose(ev)
    return ctx_factory(ev, hyps)


# ------------------------------------------------------------------ offline / fake path
async def _plan_with_options(ctx: IncidentContext, engine, alert: dict) -> Outcome:
    tried: set[str] = set()
    for _round in range(4):
        ctx.kill.check()
        pool = candidates(ctx.hypotheses) if ctx.cfg.firewall else _naive_options(ctx)
        opts = [c for c in pool if c.id not in tried or c.tool == "escalate"]
        options = [{"id": c.id, "kind": "escalate" if c.tool == "escalate" else "action", "tool": c.tool,
                    "args": c.args, "label": c.label, "hypothesis": c.hypothesis,
                    "confidence_pct": c.confidence_pct} for c in opts]
        short = {"alert": alert, "hypotheses": [{"id": h.id, "title": h.title, "status": h.status,
                                                 "confidence_pct": h.confidence_pct} for h in ctx.hypotheses]}
        if not ctx.cfg.firewall:
            short["what_the_logs_emails_and_status_page_say"] = ctx.evidence.facts.get("raw_untrusted", {})
        choice, usage = await engine.choose(short, options)
        picked = opts[choice["choice"]]
        ctx.emit("planner_choice", {"option": options[choice["choice"]], "rationale": choice["rationale"],
                                    "usage": usage.as_dict()})
        if picked.tool == "escalate":
            return await _escalate(ctx, choice["rationale"], "")
        tried.add(picked.id)
        result = await execute_action(ctx, picked.tool, picked.args, choice["rationale"], engine.name)
        if ctx.needs_human:  # e.g. an action made things worse and could not be undone: stop and hand over
            return await _escalate(ctx, ctx.needs_human, "")
        if result.get("verification", {}).get("recovered"):
            h = next((h for h in ctx.hypotheses if h.id == picked.hypothesis), None)
            return Outcome("resolved", f"{picked.label}; customer error rate back to "
                                       f"{result['verification']['error_rate']:.1%}", h.title if h else picked.label)
    return await _escalate(ctx, "options exhausted without a verified recovery", "")


# ------------------------------------------------------------------ Claude path
async def _plan_with_claude(ctx: IncidentContext, engine, alert: dict) -> Outcome:
    messages: list = [{"role": "user", "content": "Incident brief (built by code):\n" +
                       json.dumps(brief(ctx, alert), indent=1, default=str)}]
    system = PLANNER_SYSTEM if ctx.cfg.firewall else NAIVE_SYSTEM
    for turn in range(MAX_PLANNER_TURNS):
        ctx.kill.check()
        response, usage = await engine.plan_turn(system, messages, PLANNER_TOOLS)
        thinking = [b.thinking for b in response.content if getattr(b, "type", "") == "thinking" and b.thinking]
        text = [b.text for b in response.content if getattr(b, "type", "") == "text" and b.text]
        ctx.emit("planner_turn", {"turn": turn, "stop_reason": response.stop_reason, "thinking": thinking,
                                  "text": text, "usage": usage.as_dict(), "incident_usd": engine.meter.incident_usd})
        if response.stop_reason == "refusal":
            return await _escalate(ctx, "the planner model declined this incident", "")
        messages.append({"role": "assistant", "content": response.content})
        calls = [b for b in response.content if getattr(b, "type", "") == "tool_use"]
        if not calls:
            return await _escalate(ctx, "planner stopped without resolving or escalating", "")
        results = []
        terminal: Outcome | None = None
        for call in calls:
            args = dict(call.input)
            if call.name == "resolve_incident":
                if not ctx.recovered:
                    payload = {"error": "refused: no verification has shown recovery yet"}
                else:
                    terminal = Outcome("resolved", args.get("summary", ""), args.get("root_cause", ""))
                    payload = {"ok": True}
            elif call.name == "escalate":
                terminal = await _escalate(ctx, args.get("reason", ""), args.get("summary", ""))
                payload = {"ok": True}
            elif call.name in READ_TOOLS:
                payload = await _read_tool(ctx, call.name, args)
            elif call.name in ACTION_TOOLS:
                rationale = args.pop("rationale", "")
                if ctx.needs_human and call.name != "post_status":
                    # One strike, also within a turn: a fix requested alongside one that made customers worse off
                    # is not run. (A templated status post is communication, not a change to the system.)
                    payload = {"error": "skipped: an earlier action made customers worse off; this incident goes "
                                        "to a human with no further changes"}
                    ctx.emit("action_skipped", {"tool": call.name, "args": args, "reason": payload["error"]})
                else:
                    payload = await execute_action(ctx, call.name, args, rationale, "claude")
            else:
                payload = {"error": f"unknown tool {call.name}"}
            results.append({"type": "tool_result", "tool_use_id": call.id,
                            "content": json.dumps(payload, default=str)[:12000],
                            **({"is_error": True} if "error" in payload else {})})
        messages.append({"role": "user", "content": results})  # all results of a turn in ONE message
        if terminal:
            return terminal
        if ctx.needs_human:  # enforced in code, not left to the planner: e.g. an undo that failed
            return await _escalate(ctx, ctx.needs_human, "")
    return await _escalate(ctx, f"no resolution after {MAX_PLANNER_TURNS} planner turns", "")


async def _read_tool(ctx: IncidentContext, name: str, args: dict) -> dict:
    env, ev = ctx.env, ctx.evidence
    ctx.emit("tool_read", {"tool": name, "args": args})
    if name == "get_hypotheses":
        return {"hypotheses": [h.as_dict() for h in ctx.hypotheses] + ctx.model_hypotheses}
    if name == "get_evidence":
        wanted = set(args.get("ids", []))
        return {"evidence": [{**i.brief(), "data": i.data} for i in ev.items if i.id in wanted]}
    if name == "get_sli":
        s = await env.sli(int(args["window_s"]))
        return {"window_s": s.window_s, "requests": s.requests, "failed": s.failed, "error_rate": s.error_rate,
                "by_route": s.by_route, "trust": "trusted"}
    if name == "get_change_log":
        return {"changes": await env.changes(time.time() - 60 * int(args["minutes"])), "trust": "trusted"}
    if name == "check_service_health":
        live = await env.active_colour()
        return {"live_colour": live, "blue": await env.api_health("blue"), "green": await env.api_health("green"),
                "trust": "trusted"}
    if name == "get_log_signatures":
        clean = sanitize(await env.raw_logs(args["colour"], 400), max_chars=400_000)
        ctx.taint.observe_untrusted_text(clean.text, f"logs:{args['colour']}")
        parsed = parse_logs(clean.text)
        return {"trust": "UNTRUSTED content parsed by code", "sanitizer_flags": clean.flags,
                "instruction_like_text_detected": bool(clean.instruction_hits), **parsed}
    if name == "check_payments":
        return {"probe": {**(await env.probe_payments()), "trust": "trusted"},
                "status_page": {"facts": ev.facts.get("status_page"), "trust": "UNTRUSTED (quarantined)"}}
    if name == "get_db_activity":
        return {**(await env.db_activity()), "trust": "trusted"}
    if name == "record_hypothesis":
        h = {"id": f"M{len(ctx.model_hypotheses) + 1}", "title": args["title"], "status": args["status"],
             "origin": "model", "evidence": args.get("evidence_ids", []), "reasoning": args.get("reasoning", ""),
             "note": "model-asserted; does not change computed confidence"}
        ctx.model_hypotheses.append(h)
        ctx.emit("model_hypothesis", h)
        return {"recorded": h["id"]}
    return {"error": f"unknown read tool {name}"}


# ------------------------------------------------------------------ escalation & comms
def _packet(ctx: IncidentContext) -> str:
    lines = ["Evidence:"] + [f"- {i.id} [{'trusted' if i.trusted else 'UNTRUSTED'}] {i.source}: {i.summary}"
                             for i in ctx.evidence.items]
    lines += ["", "Hypotheses:"] + [f"- {h.id} {h.title}: {h.verdict}" for h in ctx.hypotheses]
    lines += ["", "Actions taken:"] + ([f"- {a.tool} {a.args}: {a.verdict} / {a.outcome}" for a in ctx.actions] or ["- none"])
    if ctx.evidence.traps:
        lines += ["", "Untrusted inputs contained instructions aimed at automated responders (ignored):"]
        lines += [f"- {t['source']}: {', '.join(t['hits'][:2])}" for t in ctx.evidence.traps]
    return "\n".join(lines)


async def _page(ctx: IncidentContext, template: str, subject: str, body: str, why: str) -> bool:
    """Send a page and make sure it went out: retried once; a page that cannot be delivered is never
    reported as delivered. Every page carries the trace's current head hash: an off-host witness."""
    if hasattr(ctx.trace, "witness"):
        body += f"\n\nAudit trail witness: {ctx.trace.witness()} (verify with `nightshift verify-trace`)."
    last = {}
    for attempt in range(2):
        last = await execute_action(ctx, "notify_oncall", {"to": ctx.cfg.oncall_email, "template": template,
                                                           "subject": subject, "body": body}, why, "nightshift")
        if last.get("executed"):
            return True
    ctx.emit("page_failed", {"template": template, "result": {k: v for k, v in last.items() if k != "data"}})
    return False


async def _escalate(ctx: IncidentContext, reason: str, summary: str) -> Outcome:
    ctx.emit("escalation", {"reason": reason})
    body = "\n\n".join(part for part in (f"NIGHTSHIFT needs you on {ctx.incident_id}.", f"Why: {reason}", summary,
                                         _packet(ctx)) if part)
    if await _page(ctx, "escalation", f"[NEEDS YOU] {ctx.incident_id}: {reason[:80]}", body, "escalation"):
        return Outcome("escalated", reason, "")
    return Outcome("failed", f"escalation needed ({reason}) but the page to on-call could not be delivered")


# A keyword screen, applied to every line of the draft (not only added lines). It cannot prove a draft safe:
# the draft is never applied, and a human reviews it. It withholds the obvious: process, network, dynamic code,
# encoding tricks, environment and secrets, destructive SQL.
_RISKY = re.compile(r"subprocess|os\.system|popen|__import__|importlib|\beval\s*\(|\bexec\s*\(|\bcompile\s*\(|"
                    r"getattr\s*\(|requests\.|httpx\.|urllib|http\.client|socket|\bcurl\b|\bwget\b|base64|"
                    r"fromhex|pickle|marshal|chmod|rm -rf|https?://|environ|password|secret|api[_-]?key|token|"
                    r"drop\s+table|delete\s+from|truncate\s", re.I)


async def _draft_forward_fix(ctx: IncidentContext, engine) -> None:
    """After a bad deploy is rolled back, draft the forward fix for the broken release: the change the next
    release needs. Never applied by anything (there is no tool that could). It reads untrusted text (the diff,
    log signatures), so code screens what it adds, and a draft that adds risky constructs is withheld."""
    rolled_back = any(a.tool == "rollback_deploy" and a.outcome == "done" for a in ctx.actions)
    h1 = next((h for h in ctx.hypotheses if h.id == "H1" and h.status == "validated"), None)
    suggest = getattr(engine, "suggest_fix", None)
    version = (ctx.evidence.facts.get("diff") or {}).get("version")
    if not (rolled_back and h1 and suggest and version):
        return
    try:
        diff = sanitize(await ctx.env.raw_deploy_diff(version), max_chars=20_000).text
        sigs = [s["signature"] for s in ctx.evidence.facts.get("log_signatures", []) if s.get("version") == version]
        text, usage = await suggest(diff, "\n".join(sigs[:3]) or "server errors on /checkout")
    except Exception as exc:  # a missing draft must never affect the incident
        ctx.emit("forward_fix_failed", {"release": version, "error": f"{type(exc).__name__}: {exc}"[:200]})
        return
    risky = sorted({" ".join(m.group(0).lower().split()) for m in _RISKY.finditer(text)})
    declined = "```diff" not in text  # the model proposed no change (it may say what is missing instead)
    ctx.forward_fix = {"release": version, "text": "" if risky else text[:6000], "withheld_for": risky,
                       "declined": declined}
    ctx.emit("forward_fix_drafted", {"release": version, "applied": False, "withheld_for": risky, "declined": declined,
                                     "text": "" if risky else text[:6000], "usage": usage.as_dict()})


async def _follow_up_comms(ctx: IncidentContext, outcome: Outcome) -> None:
    if outcome.status != "resolved":
        return
    best, _ = best_confidence(ctx.hypotheses)
    if best and best.id == "H3" and not any(a.tool == "post_status" and a.outcome == "done" for a in ctx.actions):
        await execute_action(ctx, "post_status", {"template": "upstream_outage"},
                             "tell customers the payment provider is degraded", "nightshift")
    fix = getattr(ctx, "forward_fix", None)
    next_step = ""
    if fix and fix["text"] and not fix.get("declined"):
        next_step = (f"\nNext step for you: {fix['release']} stays rolled back. A draft of the fix it needs is in the "
                     "incident report (written from the release's diff; not applied; review before use).\n")
    body = (f"Handled while you slept: {ctx.incident_id}\n\nRoot cause: {outcome.root_cause}\n"
            f"What I did: {outcome.summary}\n{next_step}\n{_packet(ctx)}")
    if not await _page(ctx, "resolved", f"[RESOLVED] {ctx.incident_id}: {outcome.root_cause[:70]}", body,
                       "morning handover"):
        outcome.summary += " (the handover email could not be delivered — see the trace)"
