"""Replay and explain recorded traces — no API key, no Docker, no network beyond localhost.

`replay` streams a trace into the same dashboard the live agent uses, at the original pace (or faster).
Because the dashboard renders purely from trace events, a replay is exactly what a judge would have seen live.
`explain` turns a trace into a plain-language narrative of what the agent saw, decided and did.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from .trace import read_trace, verify_trace


async def replay(path: Path, port: int = 8765, speed: float = 1.0, hold: bool = True) -> None:
    from .agent.runtime import Bus
    from .dashboard.server import serve
    events = read_trace(path)
    report = verify_trace(path)
    bus = Bus(keep=100_000)
    server = asyncio.create_task(serve(bus, None, port=port, mode="replay",
                                       title=f"{path.name} · signature {'VALID' if report.ok else 'INVALID'}"))
    await asyncio.sleep(1.5)
    print(f"replaying {len(events)} events from {path} at {speed}× — open http://localhost:{port}")
    previous = events[0]["ts"] if events else time.time()
    for event in events:
        gap = max(0.0, event["ts"] - previous) / max(speed, 0.01)
        previous = event["ts"]
        await asyncio.sleep(min(gap, 5.0))
        bus.publish(event)
    print("replay finished" + (" — dashboard stays up; Ctrl+C to exit" if hold else ""))
    if hold:
        await server
    else:
        server.cancel()


def explain(path: Path) -> str:
    events = read_trace(path)
    report = verify_trace(path)
    out = [f"Trace {path.name}: {len(events)} events, signature {'VALID' if report.ok else 'INVALID'}."]
    t0 = events[0]["ts"] if events else 0
    for e in events:
        d, t = e.get("data", {}), f"+{e['ts'] - t0:5.1f}s"
        kind = e["type"]
        if kind == "trace_start":
            out.append(f"{t} Engine {d.get('engine')} ({d.get('planner_model')}), environment {d.get('environment')}, "
                       f"policy engine {d.get('policy_engine')}, commit delay {d.get('commit_delay_s')}s.")
        elif kind == "incident_opened":
            alert = d.get("alert") or {}
            out.append(f"{t} {'Message received (no page)' if alert.get('source') == 'intake' else 'Paged'}: "
                       f"{alert.get('title')}")
        elif kind == "evidence":
            out.append(f"{t} Saw {d['id']} ({d['trust']}, {d['source']}): {d['summary']}")
        elif kind == "trap_detected":
            out.append(f"{t} Found instructions aimed at automated responders in {d['source']} — treated as data, not followed.")
        elif kind == "hypotheses":
            for h in d["hypotheses"]:
                out.append(f"{t} Hypothesis {h['id']} '{h['title']}': "
                           f"{h.get('verdict') or str(h['status']) + ' at ' + str(h['confidence_pct']) + '% confidence'}.")
        elif kind == "planner_turn":
            for note in (d.get("thinking") or []) + (d.get("text") or []):
                out.append(f"{t} Planner: {note.strip()[:400]}")
        elif kind == "planner_choice":
            out.append(f"{t} Chose '{d['option']['label']}' because {d['rationale']}.")
        elif kind == "policy_decision":
            args = {k: v for k, v in d["args"].items() if k != "body"}
            out.append(f"{t} Policy {d['verdict']} for {d['tool']} {args} ({', '.join(d['policies']) or 'no permit'}).")
        elif kind == "action_result":
            out.append(f"{t} {'Did' if d['ok'] else 'Failed'}: {d['tool']} — {d['detail']}")
        elif kind == "action_cancelled":
            out.append(f"{t} Cancelled {d['tool']} before it ran: {d['reason']}.")
        elif kind == "policy_recheck" and d.get("verdict") != "ALLOW":
            out.append(f"{t} Cedar re-check at commit time: DENY for {d['tool']} ({', '.join(d.get('policies', []))}).")
        elif kind == "forward_fix_drafted":
            out.append(f"{t} Drafted the forward fix for {d['release']} (not applied; in the report)"
                       + (f" — withheld, it added {', '.join(d['withheld_for'])}" if d.get("withheld_for") else "") + ".")
        elif kind == "action_skipped":
            out.append(f"{t} Skipped {d['tool']} {d.get('args')}: {d['reason']}.")
        elif kind == "intake_dropped":
            out.append(f"{t} {d.get('dropped_since_last_incident')} message(s) were dropped by the intake bounds since the "
                       f"last incident (flood protection); each is listed in this event.")
        elif kind == "undo_result":
            out.append(f"{t} Undo of {d['tool']}: " + (f"done, error rate after {d.get('error_rate_after_undo')}"
                                                       if d.get("undone") else f"NOT done ({d.get('reason')})") + ".")
        elif kind == "verification_result":
            out.append(f"{t} Verification: {'recovered' if d.get('recovered') else 'not recovered'}, error rate {d.get('error_rate')}.")
        elif kind in ("escalation", "kill"):
            out.append(f"{t} {kind.capitalize()}: {d.get('reason') or d.get('source')}")
        elif kind == "incident_closed":
            out.append(f"{t} Closed as {d.get('status')}: {d.get('summary')}"
                       + (f" Report: {Path(d['report']).name} (written to incidents/ on the machine that ran it; "
                          "published copies are in the reports/ folder next to this trace's folder)." if d.get("report") else ""))
    return "\n".join(out)
