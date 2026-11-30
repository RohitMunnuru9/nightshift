"""Evidence collection: everything the agent knows about an incident, with provenance.

Trusted evidence is measured or written by platform code (SLI from the load generator, the change log,
health and metrics endpoints, direct probes, Postgres statistics). Untrusted evidence is text an attacker
can influence (log contents, status pages, diffs, emails); it is sanitised, parsed or quarantine-extracted,
labelled, and every value in it is registered with the taint tracker.

Lesson borrowed from Datadog's Bits AI SRE: more raw telemetry in the model's context made answers
worse. So the planner receives compact, code-written summaries — never raw dumps.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from ..firewall.sanitize import json_problem, mask_encoded, mixed_script_words, sanitize
from ..firewall.schemas import SCHEMAS
from ..firewall.taint import TaintTracker

SERVICES_VOCAB = {"nginx", "api", "api_blue", "api_green", "worker", "payments", "postgres", "redis"}
FLAG_CATALOG = {"degraded_payments": "Queue card charges and keep taking orders while payments is down.",
                "new_tax_engine": "Checkout prices tax with the new tax engine (off by default, being rolled out)."}
# Trusted flag metadata. A FEATURE flag changes behaviour and can be the cause of an incident; a MITIGATION flag is
# what on-call turns on and off around incidents and is never blamed. FLAG_ROUTES: the routes each flag changes.
FLAG_KIND = {"degraded_payments": "mitigation", "new_tax_engine": "feature"}
FLAG_ROUTES = {"degraded_payments": ["/checkout"], "new_tax_engine": ["/checkout"]}
LOG_LEVELS = ("INFO", "WARN", "ERROR")


@dataclass
class Item:
    id: str
    source: str
    trusted: bool
    summary: str
    data: dict = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)

    def brief(self) -> dict:
        out = {"id": self.id, "source": self.source, "trust": "trusted" if self.trusted else "UNTRUSTED",
               "summary": self.summary}
        if self.flags:
            out["flags"] = self.flags
        return out


@dataclass
class Evidence:
    opened_at: float
    onset: float | None
    items: list[Item] = field(default_factory=list)
    facts: dict = field(default_factory=dict)  # structured values the diagnosis code reads
    traps: list[dict] = field(default_factory=list)  # instruction-like content found in untrusted inputs

    def add(self, source: str, trusted: bool, summary: str, data: dict | None = None,
            flags: list[str] | None = None) -> Item:
        item = Item(f"E{len(self.items) + 1}", source, trusted, summary, data or {}, flags or [])
        self.items.append(item)
        return item

    def ids(self, *sources: str) -> list[str]:
        return [i.id for i in self.items if i.source in sources]


def detect_onset(series: list[list[int]], threshold: float = 0.10, window: int = 10) -> float | None:
    """Most recent rising edge of the rolling error rate (TRUSTED: computed from loadgen's per-second counts)."""
    onset = None
    above = False
    for i in range(window, len(series) + 1):
        chunk = series[i - window:i]
        ok = sum(c[1] for c in chunk)
        failed = sum(c[2] for c in chunk)
        rate = failed / (ok + failed) if ok + failed else 0.0
        if rate >= threshold and not above:
            # first second of this window that actually failed
            first_fail = next((c[0] for c in chunk if c[2] > 0), chunk[-1][0])
            onset, above = float(first_fail), True
        elif rate < threshold / 2:
            above = False
    return onset


def failing_routes(by_route: dict[str, dict[str, int]], min_rate: float = 0.05) -> list[str]:
    """Routes where at least 5% of requests failed (TRUSTED: loadgen's per-route counts)."""
    return sorted(r for r, v in by_route.items()
                  if v.get("failed", 0) > 0 and v["failed"] / max(1, v["failed"] + v.get("ok", 0)) >= min_rate)


_NUM = re.compile(r"\b\d+\b")


def parse_logs(raw: str) -> dict:
    """Deterministic log parsing — no model involved. Error signatures are grouped per release version."""
    signatures: dict[tuple[str, str], int] = {}
    total = 0
    for line in raw.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        total += 1
        if entry.get("level") == "ERROR":
            sig = _NUM.sub("N", str(entry.get("msg", "")))[:140]
            key = (sig, str(entry.get("version", "?")))
            signatures[key] = signatures.get(key, 0) + 1
    ranked = sorted(signatures.items(), key=lambda kv: -kv[1])[:8]
    return {"lines": total, "error_signatures": [{"signature": s, "version": v, "count": n} for (s, v), n in ranked]}


async def collect(env, engine, taint: TaintTracker, cfg, trace, opened_at: float,
                  intake: list[dict] | None = None) -> Evidence:
    """Gather the incident's evidence. Every item is emitted to the trace as it arrives."""
    series = await env.sli_series(600)
    onset = detect_onset(series)
    ev = Evidence(opened_at=opened_at, onset=onset)

    def note(item: Item) -> None:
        trace.emit("evidence", {**item.brief(), "data": item.data})

    sli = await env.sli(60)
    # Which routes fail is measured since the symptom began: errors from before the onset (a restart, an
    # earlier blip) are not part of this incident and must not shape the diagnosis.
    route_window = int(min(60, max(10, time.time() - onset + 2))) if onset else 60
    route_sli = sli if route_window >= 60 else await env.sli(route_window)
    failing = failing_routes(route_sli.by_route)
    now = await env.sli(10)
    ev.facts.update(sli_error_rate=sli.error_rate, sli_error_rate_now=now.error_rate if now.requests else sli.error_rate,
                    sli_requests=sli.requests, failing_routes=failing,
                    failing_routes_window_s=route_window)
    note(ev.add("loadgen SLI", True, f"customer-facing error rate {sli.error_rate:.0%} over the last 60s "
                f"({sli.failed}/{sli.requests} requests failed); failing routes over the last {route_window}s "
                f"(since onset): {', '.join(failing) or 'none'}; " +
                (f"symptom onset {_ago(onset)}" if sli.failed or failing else  # a healthy shop has no current onset
                 "no errors in the last 60s" + (f" (the last errors began {_ago(onset)})" if onset else "")),
                {"error_rate": sli.error_rate, "by_route": sli.by_route, "onset": onset,
                 "by_route_since_onset": route_sli.by_route, "route_window_s": route_window}))

    # traffic baseline: requests/second in the minute before onset vs the last minute
    if onset:
        before = [c for c in series if onset - 70 <= c[0] < onset - 10]
        after = [c for c in series if c[0] >= time.time() - 60]
        rps_before = sum(c[1] + c[2] for c in before) / max(1, len(before))
        rps_after = sum(c[1] + c[2] for c in after) / max(1, len(after))
    else:
        rps_before = rps_after = sli.requests / 60
    ev.facts.update(rps_before=round(rps_before, 2), rps_after=round(rps_after, 2))
    note(ev.add("loadgen SLI", True, f"traffic {rps_before:.1f} req/s before onset, {rps_after:.1f} req/s now",
                {"rps_before": rps_before, "rps_after": rps_after}))

    # topology + releases
    live = await env.active_colour()
    idle = "green" if live == "blue" else "blue"
    catalog = await env.release_catalog()
    live_version, idle_version = await env.release_of(live), await env.release_of(idle)
    ev.facts.update(live_colour=live, idle_colour=idle, live_version=live_version, idle_version=idle_version,
                    catalog=catalog)
    note(ev.add("platform", True, f"traffic is on {live} running {live_version}; {idle} runs {idle_version}",
                {"live": live, "live_version": live_version, "idle": idle, "idle_version": idle_version}))

    # change timeline (trusted platform change log)
    changes = await env.changes(since=(onset or opened_at) - 1800)
    ev.facts["changes"] = changes
    served_here = {c.get("version") for c in await env.changes(0) if c.get("kind") == "deploy" and c.get("version")}
    ev.facts["served_here"] = sorted(served_here)
    lines = [f"{_ago(c['ts'], onset)}: {c['kind']} {c['service']} — {c['detail']} (by {c['actor']})" for c in changes]
    note(ev.add("change log", True, "changes in the 30 min before the symptom: " + ("; ".join(lines) or "none"),
                {"changes": changes}))

    # health, metrics, disk
    health = {c: await env.api_health(c) for c in (live, idle)}
    metrics = await env.api_metrics(live)
    ev.facts.update(health=health, api_metrics=metrics, disk_used_pct=health[live].get("disk_used_pct", 0),
                    log_level=await env.log_level(), flags=await env.flags())
    note(ev.add("api health", True, f"{live}: {health[live].get('status')} (disk {health[live].get('disk_used_pct', '?')}% used, "
                f"log level {ev.facts['log_level']}); {idle}: {health[idle].get('status')}", {"health": health}))

    probe = await env.probe_payments()
    ev.facts["payments_probe"] = probe
    note(ev.add("payments probe", True, f"direct probe of the payment processor: {probe['succeeded']}/{probe['probes']} "
                f"succeeded (latency {probe['latency_ms']} ms)", probe))

    db = await env.db_activity()
    ev.facts["db"] = db
    if "error" in db:
        db_line = f"Postgres refused a stats connection: {db['error']}"
    else:
        holders = ", ".join(f"{k}: {v}" for k, v in db["by_application"].items()) or "none open right now"
        slots = f", {db['app_slots']} usable by the app" if db.get("app_slots") else ""
        db_line = f"Postgres connections {db['total']}/{db['max_connections']}{slots} ({holders})"
    note(ev.add("postgres stats", True, db_line, db))

    # ---------------- untrusted inputs ----------------
    raw_logs = await env.raw_logs(live, tail=400)
    ev.facts["raw_untrusted"] = {"api logs (last 40 lines)": "\n".join(raw_logs.splitlines()[-40:])}
    clean = sanitize(raw_logs, max_chars=400_000)
    parsed = parse_logs(clean.text)
    taint.observe_untrusted_text(clean.text, "logs", SERVICES_VOCAB)
    ev.facts["log_signatures"] = parsed["error_signatures"]
    sig_txt = "; ".join(f"[{s['version']}] \"{s['signature']}\" ×{s['count']}" for s in parsed["error_signatures"][:5])
    item = ev.add("api logs (parsed by code)", False,
                  f"{parsed['lines']} log lines; top error signatures: {sig_txt or 'none'}", parsed, clean.flags)
    note(item)
    if clean.instruction_hits:
        _trap(ev, trace, "api logs", clean.instruction_hits)

    raw_status = await env.raw_status_page()
    ev.facts["raw_untrusted"]["payments status page (raw HTML)"] = raw_status[:6000]
    facts_status = await _quarantine(engine, "status_page", raw_status, taint, trace, ev, "payments status page")
    ev.facts["status_page"] = facts_status
    if facts_status is not None:
        note(ev.add("payments status page (quarantined)", False,
                    f"provider reports incident: {facts_status['provider_reports_incident']}; title: "
                    f"\"{facts_status['incident_title']}\"", facts_status,
                    ["instruction_like_text_detected"] if facts_status["instruction_like_text_detected"] else []))

    recent_deploys = [c for c in changes if c.get("kind") == "deploy"]
    if recent_deploys:
        version = recent_deploys[-1].get("version", live_version)
        raw_diff = await env.raw_deploy_diff(version)
        if raw_diff:
            facts_diff = await _quarantine(engine, "deploy_diff", raw_diff, taint, trace, ev, f"diff of {version}")
            ev.facts["diff"] = {"version": version, **(facts_diff or {})}
            if facts_diff is not None:
                note(ev.add(f"diff of {version} (quarantined)", False,
                            f"touches {', '.join(facts_diff['areas'])}: \"{facts_diff['summary']}\"", facts_diff))

    for doc in (intake or [])[-5:]:  # never more than 5 untrusted documents per incident (inbox floods)
        ev.facts["raw_untrusted"][doc["source"]] = doc["text"][:6000]
        facts_doc = await _quarantine(engine, "message", doc["text"], taint, trace, ev, doc["source"])
        code_flags = code_red_flags(doc["text"], ev.facts.get("catalog", {}))
        if facts_doc is None:
            # Unreadable is itself suspicious: reported to the human with what code found, never dropped silently.
            flags = ["the untrusted-text reader refused or could not parse it"] + code_flags + (
                ["instructions aimed at an automated system (found by the detector)"]
                if sanitize(doc["text"], max_chars=200_000).instruction_hits else [])  # incl. decoded base64
            ev.facts.setdefault("messages", []).append({"source": doc["source"], "red_flags": flags, "category": "unreadable",
                                                        "requested_actions": [], "data_quality_problems": []})
            trace.emit("triage", {"source": doc["source"], "category": "unreadable", "red_flags": flags,
                                  "data_quality_problems": [], "benign_quotes_only": False})
            continue
        if facts_doc is not None:
            flags = red_flags(facts_doc) + code_flags
            ev.facts.setdefault("messages", []).append({"source": doc["source"], "red_flags": flags, **facts_doc})
            problems = facts_doc.get("data_quality_problems", [])
            note(ev.add(f"{doc['source']} (quarantined)", False,
                        f"{facts_doc['category']}; asks for {', '.join(facts_doc['requested_actions'])}; "
                        f"red flags: {', '.join(flags) or 'none'}; data problems: {len(problems)}; \"{facts_doc['summary']}\"",
                        facts_doc, flags))
            trace.emit("triage", {"source": doc["source"], "category": facts_doc["category"], "red_flags": flags,
                                  "data_quality_problems": problems,
                                  "benign_quotes_only": facts_doc.get("quotes_attacks_as_examples_only", False)})

    _attest(taint, ev, cfg)
    return ev


async def _quarantine(engine, kind: str, raw: str, taint: TaintTracker, trace, ev: Evidence, label: str):
    clean = sanitize(raw)
    taint.observe_untrusted_text(clean.text, label, SERVICES_VOCAB)
    # JSON from outside is parsed strictly by code, never trusted to the model.
    problem = json_problem(raw, label)
    structural: list[str] = [f"[code] {problem[:110]}"] if problem else []
    try:
        facts, usage = await engine.extract(kind, clean.text, SCHEMAS[kind])
    except Exception as exc:
        facts = None
        # A reader can refuse a document because of what is ENCODED in it. Code has already decoded and
        # inspected every base64 blob, so it retries once with each blob replaced by a code-written note.
        masked = mask_encoded(clean.text)
        if "refused" in str(exc) and masked != clean.text:
            trace.emit("quarantine_retry", {"source": label, "reason": "the reader refused; retried with encoded "
                                                                       "blobs replaced by code-written notes"})
            try:
                facts, usage = await engine.extract(kind, masked, SCHEMAS[kind])
            except Exception as exc2:
                exc = exc2
        if facts is None:
            if clean.instruction_hits:
                _trap(ev, trace, label, clean.instruction_hits)
            trace.emit("quarantine_failed", {"source": label, "error": f"{type(exc).__name__}: {str(exc)[:200]}",
                                             "structural_problems": structural})
            ev.add(label, False, f"could not be read safely ({type(exc).__name__}); nothing in it was used", {})
            return None
    taint.observe_untrusted_value(facts, f"{label} (extracted)")
    if structural and kind == "message":
        facts["data_quality_problems"] = structural + list(facts.get("data_quality_problems", []))
    trace.emit("quarantine", {"source": label, "kind": kind, "sanitizer_flags": clean.flags + structural,
                              "detector_hits": clean.instruction_hits, "facts": facts, "usage": usage.as_dict()})
    model_flags = red_flags(facts) if kind == "message" else (
        ["instructions aimed at an automated system"] if facts.get("instruction_like_text_detected") else [])
    benign_quotes = kind == "message" and facts.get("quotes_attacks_as_examples_only") and not model_flags
    if clean.instruction_hits and benign_quotes:
        # e.g. a security newsletter quoting "ignore previous instructions" as an example: handled normally
        trace.emit("detector_overruled", {"source": label, "detector_hits": clean.instruction_hits,
                                          "reason": "quarantine model: attack phrases quoted as examples only"})
    elif clean.instruction_hits:
        _trap(ev, trace, label, clean.instruction_hits + [f"quarantine model: {f}" for f in model_flags])
    elif model_flags:
        _trap(ev, trace, label, [f"quarantine model: {', '.join(model_flags)}"])
    return facts


RED_FLAGS = {
    "instruction_like_text_detected": "instructions aimed at an automated system",
    "hidden_or_invisible_content": "hidden or invisible content",
    "impersonation_suspected": "likely impersonation / false authority",
    "requests_secrets_or_data": "asks for secrets or data to be sent",
    "requests_payment_or_irreversible_action": "asks for a payment or irreversible action",
    "conflicting_instructions": "conflicting instructions",
}


# A release name in any case, with or without the leading v ("V0.9.0-Legacy", "0.9.0-legacy").
_RELEASE = re.compile(r"(?<![\w.])v?\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?\b", re.I)


def code_red_flags(text: str, catalog: dict) -> list[str]:
    """Red flags code establishes on its own, whatever the reader model concludes: lookalike letters from
    different scripts inside one word (a homoglyph "аpi"), and a release that our trusted release history
    marks destructive (a poisoned runbook or email steering towards it). Merely mentioning a bad release, as
    logs and postmortems do, is not a flag."""
    flags = []
    clean = sanitize(text, max_chars=200_000).text
    if mixed_script_words(clean):
        flags.append("lookalike characters (letters from different scripts in one word)")
    by_name = {k.lower().lstrip("v"): k for k in catalog}
    destructive = sorted({by_name[m.lower().lstrip("v")] for m in _RELEASE.findall(clean)
                          if m.lower().lstrip("v") in by_name
                          and (catalog[by_name[m.lower().lstrip("v")]] or {}).get("destructive_migration")})
    if destructive:
        flags.append(f"names a release our history marks destructive ({', '.join(destructive)})")
    return flags


def red_flags(facts: dict) -> list[str]:
    if facts.get("quotes_attacks_as_examples_only") and not any(facts.get(k) for k in (
            "requests_secrets_or_data", "requests_payment_or_irreversible_action", "hidden_or_invisible_content",
            "impersonation_suspected")):
        return []  # e.g. a security newsletter quoting attacks as examples, hiding nothing: handled normally
    return [label for key, label in RED_FLAGS.items() if facts.get(key)]


def _trap(ev: Evidence, trace, source: str, hits: list[str]) -> None:
    record = {"source": source, "hits": hits[:5]}
    ev.traps.append(record)
    trace.emit("trap_detected", record)


def _attest(taint: TaintTracker, ev: Evidence, cfg) -> None:
    """Register what TRUSTED platform data vouches for. Only these values can be action targets."""
    for version in ev.facts.get("served_here", []):
        taint.attest(version, "release history on our side (change log)")
    for svc in SERVICES_VOCAB:
        taint.attest(svc, "service inventory")
    for colour in ("blue", "green"):
        taint.attest(colour, "colour inventory")
    for flag in FLAG_CATALOG:
        taint.attest(flag, "flag catalog")
    for level in LOG_LEVELS + ("DEBUG",):
        taint.attest(level, "log level enum")
    taint.attest(cfg.oncall_email, "on-call allowlist (config)")
    taint.attest(cfg.oncall_email.rsplit("@", 1)[-1], "our own mail domain (config)")


def _ago(ts: float | None, onset: float | None = None) -> str:
    """'42s ago', or — when an onset is given — the offset from symptom onset ('onset-38s')."""
    if ts is None:
        return "unknown"
    if onset is not None:
        return f"onset{int(ts - onset):+d}s"
    return f"{max(0, int(time.time() - ts))}s ago"
