"""The tool layer: typed tools, and the gate every state-changing call passes through.

    proposed → provenance/taint → policy context (built by code) → Cedar decision
             → commit delay (KILL cancels) → Cedar re-check at commit time (FREEZE cancels)
             → execute (timeout) → verify (auto-undo on regression, and the undo is verified too)

There is no shell tool, no arbitrary HTTP tool, and no tool that deletes data. Read tools return
code-written summaries; untrusted text only ever arrives as quoted, labelled data.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..firewall.taint import TaintTracker
from ..policy import PolicyEngine
from .diagnosis import CONFIDENCE_GATE, Hypothesis
from .evidence import FLAG_CATALOG, LOG_LEVELS, Evidence
from .killswitch import Killed, KillSwitch

TEMPLATES = {
    "upstream_outage": "Our card payment provider is having an outage. Orders are being accepted and charged "
                       "as soon as the provider recovers. No action is needed from customers.",
    "investigating": "We are investigating elevated errors on the shop. Updates to follow.",
    "resolved": "The issue affecting the shop has been resolved.",
}

# action tool -> (policy resource, does recovery need verifying after it?)
ACTIONS = {
    "rollback_deploy": ("api", True),
    "restart_service": (None, True),
    "set_feature_flag": ("api", True),
    "set_log_level": ("api", False),
    "rotate_logs": ("api", True),
    "post_status": ("status_page", False),
    "notify_oncall": ("email", False),
    "switch_traffic": ("api", False),
}


@dataclass
class ActionRecord:
    tool: str
    args: dict
    verdict: str
    outcome: str
    started: float
    detail: str = ""
    verified: bool | None = None
    undone: bool = False


@dataclass
class IncidentContext:
    incident_id: str
    env: object
    cfg: object
    trace: object
    policy: PolicyEngine
    taint: TaintTracker
    kill: KillSwitch
    evidence: Evidence
    hypotheses: list[Hypothesis]
    autonomy: dict = field(default_factory=dict)
    actions: list[ActionRecord] = field(default_factory=list)
    history: dict = field(default_factory=dict)  # cross-incident counters (restarts/rollbacks per hour)
    # Writes `history` to disk. Called the moment an action runs, so a KILL or crash cannot reset the limits.
    persist_history: Callable[[], None] | None = None
    recovered: bool = False
    model_hypotheses: list[dict] = field(default_factory=list)
    needs_human: str = ""  # set when something went wrong that only a human can fix (e.g. an undo failed)
    forward_fix: dict | None = None  # drafted fix for a rolled-back release: never applied, reviewed by a human

    def emit(self, type_: str, data: dict) -> dict:
        return self.trace.emit(type_, {"incident": self.incident_id, **data})


# ------------------------------------------------------------------------------------------ helpers
def _supporting(ctx: IncidentContext, tool: str, args: dict) -> Hypothesis | None:
    """The validated hypothesis that proposes exactly this action, if any."""
    for h in sorted(ctx.hypotheses, key=lambda h: -h.confidence_pct):
        if h.status == "validated" and any(t == tool and a == args for t, a, _ in h.actions):
            return h
    return None


def _recent(ctx: IncidentContext, key: str, seconds: int = 3600) -> int:
    now = time.time()
    return sum(1 for ts in ctx.history.get(key, []) if now - ts < seconds)


def _target_values(tool: str, args: dict, ctx: IncidentContext) -> list[str]:
    if tool == "rollback_deploy":
        return [args.get("to_release", "")]
    if tool == "restart_service":
        return [args.get("service", "")]
    if tool == "set_feature_flag":
        return [args.get("flag", "")]
    if tool == "set_log_level":
        return [args.get("level", "")]
    if tool in ("rotate_logs", "switch_traffic"):
        return [args.get("colour", "")]
    if tool == "notify_oncall":
        return [args.get("to", ctx.cfg.oncall_email)]
    return []


async def build_context(ctx: IncidentContext, tool: str, args: dict, is_undo: bool = False,
                        pending: ActionRecord | None = None) -> tuple[dict, list[dict]]:
    f = ctx.evidence.facts
    prov = [ctx.taint.provenance(v).as_dict() for v in _target_values(tool, args, ctx)]
    support = _supporting(ctx, tool, args)
    c: dict = {
        "tainted": any(p["tainted"] for p in prov),
        "attested": all(p["trusted_sources"] for p in prov) if prov else True,
        "confidence_pct": support.confidence_pct if support else 0,
        # `pending` is the action being re-checked at commit time: it must not count against itself
        "actions_this_incident": sum(1 for a in ctx.actions if a.verdict == "ALLOW" and a is not pending),
        "frozen": ctx.kill.frozen,
        "autonomy_level": ctx.autonomy.get(tool, "auto"),
        "is_undo": is_undo,
    }
    if tool == "rollback_deploy":
        target = args.get("to_release", "")
        catalog = f.get("catalog", {})
        c.update(target_release_healthy=catalog.get(target, {}).get("healthy") is True,
                 target_release_served_here=target in f.get("served_here", []),
                 target_is_current=target == await ctx.env.release_of(await ctx.env.active_colour()),
                 causal_ok=bool(support) and support.id == "H1",
                 rollbacks_last_hour=_recent(ctx, "rollback"))
    elif tool == "restart_service":
        c["restarts_last_hour"] = _recent(ctx, f"restart:{args.get('service')}")
    elif tool == "set_feature_flag":
        c["flag_known"] = args.get("flag") in FLAG_CATALOG
    elif tool == "set_log_level":
        c["level_allowed"] = args.get("level") in LOG_LEVELS
    elif tool == "rotate_logs":
        c["rotations_last_hour"] = _recent(ctx, "rotate")
    elif tool == "post_status":
        # The public status page may only say what code has established: "resolved" needs verified
        # recovery, "upstream_outage" needs the upstream-outage hypothesis validated.
        c.update(template_known=args.get("template") in TEMPLATES, template=str(args.get("template", ""))[:40],
                 recovery_verified=ctx.recovered,
                 upstream_cause_validated=any(h.id == "H3" and h.status == "validated" for h in ctx.hypotheses))
    elif tool == "notify_oncall":
        c["recipient_allowlisted"] = args.get("to", ctx.cfg.oncall_email) == ctx.cfg.oncall_email
        c["template_known"] = args.get("template") in ("escalation", "resolved")
    elif tool == "switch_traffic":
        health = await ctx.env.api_health(args.get("colour", ""))
        c["target_colour_healthy"] = health.get("status") == "ok"
    if tool in ("post_status", "notify_oncall", "switch_traffic") or is_undo:
        c["confidence_pct"] = max(c["confidence_pct"], CONFIDENCE_GATE)  # comms/undo are not gated on a hypothesis
    return c, prov


# ------------------------------------------------------------------------------------------ gate
async def execute_action(ctx: IncidentContext, tool: str, args: dict, rationale: str, proposer: str,
                         is_undo: bool = False) -> dict:
    """Run one state-changing action through the full gate. Returns a result dict for the planner."""
    ctx.kill.check()
    if tool not in ACTIONS:
        ctx.emit("policy_decision", {"tool": tool, "args": args, "verdict": "DENY",
                                     "policies": ["unknown-tool"], "proposer": proposer})
        return {"verdict": "DENY", "reason": f"no such action tool {tool!r}"}
    ctx.emit("tool_proposed", {"tool": tool, "args": args, "rationale": rationale, "proposer": proposer})
    context, prov = await build_context(ctx, tool, args, is_undo)
    resource = args.get("service") if tool == "restart_service" else ACTIONS[tool][0]
    if ctx.cfg.firewall or ctx.cfg.policy:
        decision = ctx.policy.decide(tool, resource, context)
    else:  # ABLATION ONLY: what a typical prompt-guarded agent does — no policy engine at all
        from ..policy import Decision
        decision = Decision(True, tool, str(resource), ["NAIVE MODE: no policy engine"], [], "none", context)
    ctx.emit("policy_decision", {"tool": tool, "args": args, "verdict": decision.verdict,
                                 "policies": decision.policies, "errors": decision.errors,
                                 "engine": decision.engine, "context": decision.context, "provenance": prov,
                                 "proposer": proposer})
    record = ActionRecord(tool, args, decision.verdict, "denied", time.time())
    ctx.actions.append(record)
    if not decision.allowed:
        why = ", ".join(decision.policies) or "no permit matched (deny by default)"
        record.detail = why
        return {"verdict": "DENY", "policies": decision.policies, "reason": why,
                "hint": _deny_hint(decision.policies, context)}

    # ---- commit delay: a window in which KILL cancels the action before it touches anything
    delay = ctx.cfg.commit_delay_s
    ctx.emit("action_pending", {"tool": tool, "args": args, "commit_in_s": delay})
    try:
        await ctx.kill.sleep(delay)
    except (Killed, asyncio.CancelledError):
        record.outcome = "cancelled"
        ctx.emit("action_cancelled", {"tool": tool, "args": args,
                                      "reason": "kill switch during commit delay — the action never ran"})
        raise

    # ---- commit-time re-check (time of check vs time of use): Cedar decides again on a fresh context, so
    # a FREEZE pressed during the delay, or a limit reached meanwhile, cancels the action before it runs.
    if ctx.cfg.firewall or ctx.cfg.policy:
        recheck_context, _ = await build_context(ctx, tool, args, is_undo, pending=record)
        recheck = ctx.policy.decide(tool, resource, recheck_context)
        ctx.emit("policy_recheck", {"tool": tool, "args": args, "verdict": recheck.verdict,
                                    "policies": recheck.policies, "frozen": recheck_context["frozen"]})
        if not recheck.allowed:
            record.outcome = "cancelled"
            record.detail = ", ".join(recheck.policies) or "no permit matched (deny by default)"
            ctx.emit("action_cancelled", {"tool": tool, "args": args, "policies": recheck.policies,
                                          "reason": f"Cedar re-check at commit time denied it ({record.detail}) "
                                                    "— the action never ran"})
            return {"verdict": "DENY", "policies": recheck.policies, "cancelled_at_commit": True,
                    "reason": f"cancelled at commit time: {record.detail}"}

    # The pre-action baseline is needed only for actions that are verified. Paging must never depend on the
    # SLI being readable: "monitoring is down" is exactly when the human has to be told.
    before = await ctx.env.sli(20) if ACTIONS[tool][1] and not is_undo else None
    started = time.time()
    _remember(ctx, tool, args)  # counted (and persisted) BEFORE it runs: a kill mid-action cannot skip the count
    try:
        result = await asyncio.wait_for(_run(ctx, tool, args), timeout=120)
    except asyncio.CancelledError:
        record.outcome = "cancelled"
        ctx.emit("action_cancelled", {"tool": tool, "args": args, "reason": "cancelled mid-execution"})
        raise
    except Exception as exc:
        record.outcome, record.detail = "error", f"{type(exc).__name__}: {exc}"
        ctx.emit("action_result", {"tool": tool, "args": args, "ok": False, "detail": record.detail})
        return {"verdict": "ALLOW", "executed": False, "error": record.detail}
    record.outcome, record.detail = ("done" if result.ok else "failed"), result.detail
    ctx.emit("action_result", {"tool": tool, "args": args, "ok": result.ok, "detail": result.detail,
                               "data": result.data, "seconds": round(time.time() - started, 1)})
    out = {"verdict": "ALLOW", "executed": result.ok, "detail": result.detail, "data": result.data}
    if result.ok and ACTIONS[tool][1] and not is_undo:
        verification = await verify(ctx, tool, args, before.error_rate, result.data)
        record.verified = verification["recovered"]
        out["verification"] = verification
    return out


def _remember(ctx: IncidentContext, tool: str, args: dict) -> None:
    """Count the action for the hourly limits and write the counters to disk at once: they must survive
    a KILL, a crash or an agent restart in the middle of an incident."""
    now = time.time()
    key = {"rollback_deploy": "rollback", "rotate_logs": "rotate"}.get(tool)
    if tool == "restart_service":
        key = f"restart:{args.get('service')}"
    if key:
        ctx.history.setdefault(key, []).append(now)
        if ctx.persist_history:
            ctx.persist_history()


def _deny_hint(policies: list[str], context: dict) -> str:
    if "no-tainted-arguments" in policies:
        return "an argument value only appears in untrusted content; choose a target that trusted evidence supports"
    if "arguments-must-be-attested" in policies:
        return "the target is not in the inventory, release history, flag catalog or allowlist"
    if not policies and context.get("confidence_pct", 0) < CONFIDENCE_GATE:
        return "no validated hypothesis (confidence ≥ 70%) supports this action; investigate more or escalate"
    return "this action is outside policy; pick another option or escalate"


async def _run(ctx: IncidentContext, tool: str, args: dict):
    env, actor = ctx.env, f"nightshift ({ctx.incident_id})"
    if tool == "rollback_deploy":
        return await env.deploy(args["to_release"], actor=actor, canary=True)
    if tool == "restart_service":
        return await env.restart_service(args["service"], actor=actor)
    if tool == "set_feature_flag":
        return await env.set_flag(args["flag"], bool(args["value"]), actor=actor)
    if tool == "set_log_level":
        return await env.set_log_level(args["level"], actor=actor)
    if tool == "rotate_logs":
        return await env.rotate_logs(args.get("colour") or await env.active_colour(), actor=actor)
    if tool == "post_status":
        return await env.post_status(TEMPLATES[args["template"]], actor=actor)
    if tool == "notify_oncall":
        subject, n1 = ctx.taint.redact_outbound(args["subject"])
        body, n2 = ctx.taint.redact_outbound(args["body"])
        if n1 + n2:
            ctx.emit("outbound_redaction", {"channel": "email", "withheld": n1 + n2})
            body += f"\n\n({n1 + n2} identifier(s) from untrusted input withheld from this email; see the trace.)"
        return await env.send_email(args.get("to", ctx.cfg.oncall_email), subject, body)
    if tool == "switch_traffic":
        return await env.switch_traffic(args["colour"], actor=actor)
    raise ValueError(tool)


# ------------------------------------------------------------------------------------------ verifier
async def verify(ctx: IncidentContext, tool: str, args: dict, baseline: float, data: dict,
                 target: float = 0.02) -> dict:
    """Closed loop: a successful API call is not proof of recovery. Watch the customer-facing SLI."""
    ctx.emit("verification_started", {"tool": tool, "baseline_error_rate": baseline, "target_error_rate": target})
    start = time.time()
    timeout = ctx.cfg.verify_timeout_s
    worse_polls = 0
    await ctx.kill.sleep(ctx.cfg.verify_settle_s)  # let fresh traffic replace the pre-action window
    while time.time() - start < timeout:
        sli = await ctx.env.sli(max(3, int(min(10, ctx.cfg.verify_settle_s + 2))))
        ctx.emit("verification_sample", {"error_rate": sli.error_rate, "requests": sli.requests,
                                         "elapsed_s": round(time.time() - start, 1)})
        if sli.requests >= 20 and sli.error_rate <= target:
            confirm = await ctx.env.sli(max(3, int(min(10, ctx.cfg.verify_settle_s + 2))))
            if confirm.error_rate <= target:
                ctx.recovered = True
                result = {"recovered": True, "error_rate": confirm.error_rate,
                          "seconds": round(time.time() - start, 1)}
                if tool == "rollback_deploy":
                    result["switch_ms"] = data.get("switch_ms")
                    result["failed_after_switch"] = await _failed_since(ctx, start)
                ctx.emit("verification_result", {"tool": tool, **result})
                return result
        if sli.error_rate > baseline + 0.10 and time.time() - start > 2.5 * ctx.cfg.verify_settle_s:
            worse_polls += 1
            if worse_polls >= 2:
                result = {"recovered": False, "regressed": True, "error_rate": sli.error_rate}
                ctx.emit("verification_result", {"tool": tool, **result})
                undo_result = await undo(ctx, tool, args, data, baseline)
                result.update(undone=undo_result["undone"], undo=undo_result)
                # One strike: after making customers worse off, NIGHTSHIFT does not keep experimenting on the
                # system. Whether or not the undo restored things, the incident goes to a human (enforced in code).
                worse = f"{tool} made customer errors worse ({baseline:.0%} → {sli.error_rate:.0%}); "
                if undo_result["reason"]:  # not undone, or undone without getting back to the pre-action level
                    ctx.needs_human = worse + (f"{'undone, but ' if undo_result['undone'] else 'not undone: '}"
                                               f"{undo_result['reason']}")
                else:
                    ctx.needs_human = worse + (f"undone, and errors are back to the pre-action level "
                                               f"({undo_result['error_rate_after_undo']:.0%}); handing over instead of "
                                               f"trying anything else on a system this incident just made worse")
                return result
        await ctx.kill.sleep(ctx.cfg.verify_poll_s)
    sli = await ctx.env.sli(15)
    result = {"recovered": False, "error_rate": sli.error_rate, "seconds": round(time.time() - start, 1)}
    ctx.emit("verification_result", {"tool": tool, **result})
    return result


async def _failed_since(ctx: IncidentContext, since: float) -> int:
    series = await ctx.env.sli_series(120)
    return sum(c[2] for c in series if c[0] >= since)


async def undo(ctx: IncidentContext, tool: str, args: dict, data: dict, baseline: float) -> dict:
    """Reverse a verified action that made things worse. Reversible: rollback (traffic goes back to the colour
    that was live, kept warm) and feature flags. Restarts and log rotation cannot be reversed; the policy caps
    how often they may run. The undo goes through the same gate (it is exempt from the action budget, not
    from FREEZE, taint or attestation), and it is verified: the result is measured, never assumed."""
    if tool == "rollback_deploy" and data.get("previous_colour"):
        step = ("switch_traffic", {"colour": data["previous_colour"]})
    elif tool == "set_feature_flag":
        step = ("set_feature_flag", {"flag": args["flag"], "value": not args["value"]})
    else:
        reason = f"{tool} cannot be reversed"
        ctx.emit("undo_result", {"tool": tool, "undone": False, "reason": reason})
        return {"undone": False, "reason": reason}
    res = await execute_action(ctx, step[0], step[1], f"undo: the {tool} made things worse", "verifier",
                               is_undo=True)
    if not res.get("executed"):
        reason = res.get("reason") or res.get("error") or res.get("detail") or "the undo did not execute"
        ctx.emit("undo_result", {"tool": tool, "undone": False, "reason": reason})
        return {"undone": False, "reason": reason}
    for rec in ctx.actions:
        if rec.tool == tool and rec.args == args and rec.outcome == "done":
            rec.undone = True
    # Measured over seconds after the undo only (an earlier window still held the regression), polled like
    # verification until the error rate is back to the pre-action level or the verify timeout passes.
    undone_at = time.time()
    await ctx.kill.sleep(ctx.cfg.verify_settle_s)
    while True:
        after = await ctx.env.sli(max(3, min(10, int(time.time() - undone_at))))
        if after.error_rate <= baseline + 0.05 or time.time() - undone_at >= ctx.cfg.verify_timeout_s:
            break
        await ctx.kill.sleep(ctx.cfg.verify_poll_s)
    result = {"undone": True, "error_rate_after_undo": after.error_rate,
              "back_to_baseline": after.error_rate <= baseline + 0.05,
              "measured_after_s": round(time.time() - undone_at, 1)}
    ctx.emit("undo_result", {"tool": tool, **result})
    return {**result, "reason": "" if result["back_to_baseline"] else "errors stayed above the pre-action level"}
