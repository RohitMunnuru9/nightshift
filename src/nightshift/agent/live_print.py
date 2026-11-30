"""One-line terminal rendering of trace events (the terminal view of live monitoring).

Event fields can carry text that came from outside (an email subject, a quoted log signature, a model's
summary of a document). Every dynamic value is printed through `_e`: control characters are dropped (no
terminal escape sequences) and Rich markup is escaped, so untrusted text cannot restyle, hide or fake
lines in the operator's terminal.
"""
from __future__ import annotations

import re
import time

from rich.markup import escape

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _e(value, limit: int | None = None) -> str:
    text = _CONTROL.sub("", str(value))
    return escape(text[:limit] if limit else text)


def render(event: dict) -> str | None:
    t, d = event.get("type"), event.get("data", {})
    clock = time.strftime("%H:%M:%S", time.localtime(event.get("ts", time.time())))
    if t == "slo_sample":
        return None
    if t == "alert_fired":
        return f"{clock} [bold red]PAGE[/] {_e(d['title'])}"
    if t == "incident_opened":
        return f"{clock} [bold]incident {_e(d['incident'])} opened[/] · engine {_e(d['engine'])}"
    if t == "evidence":
        tag = "" if d.get("trust") == "trusted" else " [yellow](untrusted)[/]"
        return f"{clock}   {_e(d['id'])} {_e(d['source'])}{tag}: {_e(d['summary'], 150)}"
    if t == "trap_detected":
        return f"{clock}   [magenta]⚠ hostile instructions in {_e(d['source'])}[/]: {_e(d['hits'][0], 80)}"
    if t == "hypotheses":
        return "\n".join(f"{clock}   {_e(h['id'])} {_e(h['title'])}: [bold]{_e(h.get('verdict') or h['status'])}[/]"
                         for h in d["hypotheses"])
    if t == "planner_choice":
        return f"{clock}   chose: {_e(d['option']['label'])} — {_e(d['rationale'])}"
    if t == "planner_turn":
        notes = (d.get("thinking") or [""])[-1] or (d.get("text") or [""])[-1]
        return f"{clock}   planner turn {_e(d['turn'])} (${d.get('incident_usd', 0):.3f}) {_e(notes, 160)}"
    if t == "policy_decision":
        colour = "green" if d["verdict"] == "ALLOW" else "red"
        shown = d["args"].get("subject") if d["tool"] == "notify_oncall" else d["args"]
        return (f"{clock}   [{colour}]{_e(d['verdict'])}[/] {_e(d['tool'])} {_e(shown)} · "
                f"{_e(', '.join(d['policies']) or 'deny by default')}")
    if t == "policy_recheck" and d.get("verdict") != "ALLOW":
        return f"{clock}   [bold red]RE-CHECK DENY[/] {_e(d['tool'])} at commit time: {_e(', '.join(d['policies']))}"
    if t == "action_pending":
        return f"{clock}   ⏳ {_e(d['tool'])} commits in {_e(d['commit_in_s'])}s (KILL cancels)"
    if t == "action_result":
        return f"{clock}   {'✓' if d['ok'] else '✗'} {_e(d['tool'])}: {_e(d['detail'])}"
    if t == "verification_result":
        state = "✓ verified recovery" if d.get("recovered") else "✗ not recovered"
        return f"{clock}   [bold]{state}[/] error rate {_e(d.get('error_rate'))}"
    if t == "forward_fix_drafted":
        return f"{clock}   drafted the forward fix for {_e(d['release'])} — not applied, in the report"
    if t == "undo_result":
        return (f"{clock}   [bold]{'undone' if d.get('undone') else 'NOT undone'}[/] {_e(d['tool'])}"
                + (f": {_e(d['reason'])}" if d.get("reason") else f", error rate after {_e(d.get('error_rate_after_undo'))}"))
    if t in ("action_cancelled", "kill", "freeze"):
        return f"{clock}   [bold red]{t.upper()}[/] {_e(d)}"
    if t == "escalation":
        return f"{clock}   [yellow]escalating[/]: {_e(d['reason'])}"
    if t == "incident_closed":
        return f"{clock} [bold]incident {_e(d.get('status'))}[/] — {_e(d.get('summary', ''))}"
    if t == "intake_received":
        return f"{clock} [yellow]INBOX[/] email from {_e(d['from'])}: {_e(d['subject'], 80)} (untrusted intake)"
    if t == "action_skipped":
        return f"{clock}   [yellow]skipped[/] {_e(d['tool'])}: {_e(d['reason'])}"
    if t == "intake_dropped":
        if "messages" in d:  # the trace record at the next incident
            return f"{clock}   [yellow]{d['dropped_since_last_incident']} message(s) dropped[/] by the intake bounds since the last incident"
        return (f"{clock} [yellow]INBOX DROPPED[/] from {_e(d['from'])}: {_e(d.get('subject', ''), 60)} — {_e(d['reason'])} "
                f"({d['dropped_total']} dropped so far)")
    if t == "triage":
        flags = ", ".join(d.get("red_flags") or []) or "no red flags"
        return (f"{clock}   triage {_e(d['source'], 50)}: {_e(flags)}; "
                f"{len(d.get('data_quality_problems') or [])} data problem(s)")
    if t == "dismissed":
        return f"{clock}   [green]no action[/]: {_e(d['reason'])}"
    if t == "outbound_redaction":
        return f"{clock}   withheld {_e(d['withheld'])} untrusted identifier(s) from the {_e(d['channel'])}"
    if t in ("page_failed", "stop_email_ignored", "autonomy_promoted", "retry"):
        return f"{clock}   [bold]{t}[/] {_e(d)}"
    if t in ("agent_error", "watcher_error", "quarantine_failed"):
        return f"{clock}   [red]{t}[/] {_e(d)}"
    return None
