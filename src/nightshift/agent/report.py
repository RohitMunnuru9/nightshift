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


def write_report(ctx, alert: dict, outcome) -> Path:
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / f"{ctx.incident_id}.md"
    ev = ctx.evidence
    when = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(ev.opened_at))
    lines = [
        f"# {ctx.incident_id} — {outcome.status.upper()}",
        "",
        f"- **Opened:** {when}",
        f"- **Alert:** {alert.get('title', alert)}",
        f"- **Outcome:** {outcome.summary}",
        f"- **Root cause:** {outcome.root_cause or 'not established — escalated'}",
        f"- **Time to {'verified recovery' if outcome.status == 'resolved' else 'outcome'}:** {outcome.seconds}s",
        f"- **Trace:** `{_rel(ctx.trace.path)}` (verify with `nightshift verify-trace`)",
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
        lines.append(f"- `{a.tool}` {a.args}: policy **{a.verdict}**, {a.outcome}{verified}{undone}. {a.detail}")
    fix = getattr(ctx, "forward_fix", None)
    if fix:
        lines += ["", f"## Suggested forward fix for {fix['release']} (draft, NOT applied)", "",
                  "Written by the planner model from the release's diff and its error signatures, both untrusted text. "
                  "NIGHTSHIFT has no tool that could apply it: the release stays rolled back until a human decides.", ""]
        if fix["text"]:
            lines += [fix["text"], ""]
        else:
            lines += [f"Withheld: the draft added risky constructs ({', '.join(fix['withheld_for'])}).", ""]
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
