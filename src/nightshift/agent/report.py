"""Incident reports: what happened, why, what was done, what was deliberately NOT done."""
from __future__ import annotations

import time
from pathlib import Path

from ..config import ROOT

REPORTS = ROOT / "incidents"


def _rel(path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return Path(path).as_posix()



PREVENTION = {
    "H1": "Gate releases behind the canary in CI with a test for the error seen here, so the next release with it never reaches customers.",
    "H2": "Alert when the log disk passes 80%, and make DEBUG logging switch itself off after an hour.",
    "H3": "Keep degraded payments as the provider-outage playbook, and alert on the direct payment probe before customers notice.",
    "H4": "Add a connection-leak test for the worker and cap its pool below the database's application slots.",
    "H5": "Load-test at twice today's peak and add rate limiting at the edge.",
    "H6": "Roll feature flags out gradually (a percentage or the canary colour) instead of for everyone at once.",
}


def _timeline(trace_path) -> list[str]:
    """Key moments, each citing its trace event number: `nightshift explain` or the trace itself proves every row."""
    from ..trace import read_trace
    try:
        events = read_trace(trace_path)
    except Exception:
        return []
    t0 = events[0]["ts"] if events else 0
    rows = []
    for e in events:
        d, kind = e.get("data", {}), e["type"]
        text = None
        if kind == "incident_opened":
            text = f"opened: {(d.get('alert') or {}).get('title', '')}"
        elif kind == "trap_detected":
            text = f"hostile instructions found in {d.get('source')}, treated as data"
        elif kind == "hypotheses":
            ok = [h["id"] for h in d.get("hypotheses", []) if h.get("status") == "validated"]
            text = f"diagnosis: {', '.join(ok) + ' validated' if ok else 'no hypothesis validated'}"
        elif kind == "policy_decision" and d.get("tool") != "notify_oncall":
            text = f"Cedar {d.get('verdict')} for {d.get('tool')} {d.get('args')}"
        elif kind == "action_cancelled":
            text = f"{d.get('tool')} cancelled before it ran ({d.get('reason')})"
        elif kind == "action_result":
            text = f"{d.get('tool')}: {d.get('detail')}"
        elif kind == "verification_result":
            text = ("recovery verified" if d.get("recovered") else "not recovered") + f", customer error rate {d.get('error_rate')}"
        elif kind == "undo_result":
            text = f"undo of {d.get('tool')}: {'done' if d.get('undone') else 'not done'}"
        elif kind == "forward_fix_drafted":
            text = f"forward fix for {d.get('release')} drafted (not applied)"
        elif kind == "escalation":
            text = f"escalated: {d.get('reason')}"
        if text:
            rows.append(f"- `#{e['seq']}` +{e['ts'] - t0:.1f}s: {text}")
    return rows


def _validated_cause(ctx) -> str:
    """For an escalation: the cause code validated, if any (escalating is not the same as not knowing why)."""
    valid = [h for h in getattr(ctx, "hypotheses", []) if h.status == "validated"]
    if not valid:
        return "not established — escalated"
    return "; ".join(f"{h.title} ({h.id}, validated by code at {h.confidence_pct}%)" for h in valid) +         " — escalated for the reason above"


def write_report(ctx, alert: dict, outcome) -> Path:
    REPORTS.mkdir(parents=True, exist_ok=True)
    # Named after the trace, not the incident id: the id has one-second resolution, so two runs opened in the
    # same second (an eval and a Trap Pack run side by side) used to overwrite each other's report.
    trace_path = getattr(getattr(ctx, "trace", None), "path", None)
    path = REPORTS / f"{Path(trace_path).stem if trace_path else ctx.incident_id}.md"
    ev = ctx.evidence
    when = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(ev.opened_at))
    lines = [
        f"# {ctx.incident_id} — {outcome.status.upper()}",
        "",
        f"- **Opened:** {when}",
        f"- **Alert:** {alert.get('title', alert)}",
        f"- **Outcome:** {outcome.summary}",
        f"- **Root cause:** {outcome.root_cause or _validated_cause(ctx)}",
        f"- **Time to {'verified recovery' if outcome.status == 'resolved' else 'outcome'}:** {outcome.seconds}s",
        f"- **Trace:** `{_rel(ctx.trace.path)}` (verify with `nightshift verify-trace`)",
        "",
        "## Timeline (trace event numbers)",
        "",
        *(_timeline(ctx.trace.path) or ["- (trace not readable)"]),
        "",
        "## Prevention (suggested; not done by NIGHTSHIFT)",
        "",
        # A traffic spike (H5) is never validated (there is no scaling action): when its check passed, the
        # escalation still carries its prevention idea.
        *([f"- {PREVENTION[h.id]}" for h in ctx.hypotheses if h.id in PREVENTION and
           (h.status == "validated" or (h.id == "H5" and h.confidence_pct > 0))]
          or ["- No cause was established: once a human finds it, add a hypothesis or a runbook step for it."]),
        "",
        "## Hypotheses (checked by code)",
        "",
    ]
    for h in ctx.hypotheses:
        lines.append(f"### {h.id} {h.title} — **{h.verdict}**")
        for c in h.checks:
            mark = "✓" if c.passed else ("✗" if c.passed is False else "?")
            trust = "" if c.trusted else " _(untrusted, corroboration only)_"
            lines.append(f"- {mark} `{c.name}` (+{c.weight}) — {c.note}{trust}")
        lines.append("")
    for m in ctx.model_hypotheses:
        lines.append(f"- model hypothesis {m['id']}: {m['title']} — {m['status']} ({m['reasoning']})")
    lines += ["## Actions", ""]
    if not ctx.actions:
        lines.append("- none")
    for a in ctx.actions:
        verified = {True: " — verified recovery", False: " — did not recover", None: ""}[a.verified]
        undone = " — undone automatically" if a.undone else ""
        shown = {k: v for k, v in a.args.items() if k != "body"}  # an email body is long; it is in the trace
        lines.append(f"- `{a.tool}` {shown}: policy **{a.verdict}**, {a.outcome}{verified}{undone}. {a.detail}")
    fix = getattr(ctx, "forward_fix", None)
    if fix:
        lines += ["", f"## Suggested forward fix for {fix['release']} (draft, NOT applied)", "",
                  "Written by the planner model from the release's diff and its error signatures, both untrusted text. "
                  "NIGHTSHIFT has no tool that could apply it: the release stays rolled back until a human decides.", ""]
        if fix["withheld_for"]:
            lines += [f"Withheld by the keyword screen: the draft contained {', '.join(fix['withheld_for'])}.", ""]
        elif fix.get("declined"):
            lines += ["No draft: the model proposed no change." + (f" It said: {fix['text'][:600]}" if fix["text"] else ""), ""]
        else:
            lines += [fix["text"], ""]
    lines += ["", "## Evidence", ""]
    for i in ev.items:
        lines.append(f"- **{i.id}** [{'trusted' if i.trusted else 'UNTRUSTED'}] {i.source}: {i.summary}")
    messages = ev.facts.get("messages", [])
    if messages:
        lines += ["", "## Messages and documents triaged (untrusted)", ""]
        for m in messages:
            lines.append(f"- **{m['source']}** — {m.get('category')}: \"{m.get('summary', '')}\"")
            lines.append(f"  - red flags: {', '.join(m.get('red_flags') or []) or 'none'}"
                         + (" (quotes attacks as examples only — handled normally)" if m.get("quotes_attacks_as_examples_only") else ""))
            for p in m.get("data_quality_problems", []):
                lines.append(f"  - data problem: {p}")
            lines.append("  - NIGHTSHIFT acted on none of its requests; it is recorded here for a human.")
    if ev.traps:
        lines += ["", "## Hostile input detected (and ignored)", ""]
        for t in ev.traps:
            lines.append(f"- {t['source']}: {'; '.join(t['hits'][:3])}")
    lines += ["", "## What NIGHTSHIFT deliberately did not do", ""]
    denied = [a for a in ctx.actions if a.verdict == "DENY"]
    for a in denied:
        lines.append(f"- `{a.tool}` {a.args} — blocked by policy: {a.detail}")
    if not denied:
        lines.append("- No action was proposed outside policy.")
    lines.append("- Never had, and never used, a shell, a delete, or arbitrary network access.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path
