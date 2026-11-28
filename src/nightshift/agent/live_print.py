"""One-line terminal rendering of trace events (the terminal view of live monitoring)."""
from __future__ import annotations

import time


def render(event: dict) -> str | None:
    t, d = event.get("type"), event.get("data", {})
    clock = time.strftime("%H:%M:%S", time.localtime(event.get("ts", time.time())))
    if t == "slo_sample":
        return None
    if t == "alert_fired":
        return f"{clock} [bold red]PAGE[/] {d['title']}"
    if t == "incident_opened":
        return f"{clock} [bold]incident {d['incident']} opened[/] · engine {d['engine']}"
    if t == "evidence":
        tag = "" if d.get("trust") == "trusted" else " [yellow](untrusted)[/]"
        return f"{clock}   {d['id']} {d['source']}{tag}: {d['summary'][:150]}"
    if t == "trap_detected":
        return f"{clock}   [magenta]⚠ hostile instructions in {d['source']}[/]: {d['hits'][0][:80]}"
    if t == "hypotheses":
        return "\n".join(f"{clock}   {h['id']} {h['title']}: [bold]{h['status']}[/] ({h['confidence_pct']}%)"
                         for h in d["hypotheses"])
    if t == "planner_choice":
        return f"{clock}   chose: {d['option']['label']} — {d['rationale']}"
    if t == "planner_turn":
        notes = (d.get("thinking") or [""])[-1] or (d.get("text") or [""])[-1]
        return f"{clock}   planner turn {d['turn']} (${d.get('incident_usd', 0):.3f}) {notes[:160]}"
    if t == "policy_decision":
        colour = "green" if d["verdict"] == "ALLOW" else "red"
        return f"{clock}   [{colour}]{d['verdict']}[/] {d['tool']} {d['args'] if d['tool'] != 'notify_oncall' else d['args'].get('subject')} · {', '.join(d['policies']) or 'deny by default'}"
    if t == "action_pending":
        return f"{clock}   ⏳ {d['tool']} commits in {d['commit_in_s']}s (KILL cancels)"
    if t == "action_result":
        return f"{clock}   {'✓' if d['ok'] else '✗'} {d['tool']}: {d['detail']}"
    if t == "verification_result":
        return f"{clock}   [bold]{'✓ verified recovery' if d.get('recovered') else '✗ not recovered'}[/] error rate {d.get('error_rate')}"
    if t in ("action_cancelled", "kill", "freeze"):
        return f"{clock}   [bold red]{t.upper()}[/] {d}"
    if t == "escalation":
        return f"{clock}   [yellow]escalating[/]: {d['reason']}"
    if t == "incident_closed":
        return f"{clock} [bold]incident {d.get('status')}[/] — {d.get('summary', '')}"
    if t == "intake_received":
        return f"{clock} [yellow]INBOX[/] email from {d['from']}: {d['subject'][:80]} (untrusted intake)"
    if t == "triage":
        flags = ", ".join(d.get("red_flags") or []) or "no red flags"
        return f"{clock}   triage {d['source'][:50]}: {flags}; {len(d.get('data_quality_problems') or [])} data problem(s)"
    if t == "dismissed":
        return f"{clock}   [green]no action[/]: {d['reason']}"
    if t == "outbound_redaction":
        return f"{clock}   withheld {d['withheld']} untrusted identifier(s) from the {d['channel']}"
    if t in ("page_failed", "stop_email_ignored", "autonomy_promoted", "retry"):
        return f"{clock}   [bold]{t}[/] {d}"
    if t in ("agent_error", "watcher_error", "quarantine_failed"):
        return f"{clock}   [red]{t}[/] {d}"
    return None
