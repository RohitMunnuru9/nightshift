"""The long-running agent: watch the SLO, open incidents, run them, keep the dashboard live."""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from pathlib import Path

from ..firewall.sanitize import sanitize
from ..firewall.taint import TaintTracker
from ..models import CostMeter, make_engine
from ..policy import PolicyEngine
from ..trace import TraceWriter
from .incident import Outcome, prepare, run_blind, run_incident
from .killswitch import Killed, KillSwitch, _iso_ts as _ts
from .tools import IncidentContext
from .watcher import alert_from, burn_rates, should_page


class Bus:
    """In-process pub/sub feeding the dashboard. Keeps recent history for late joiners."""

    def __init__(self, keep: int = 3000):
        self.history: deque[dict] = deque(maxlen=keep)
        self.queues: set[asyncio.Queue] = set()

    def publish(self, event: dict) -> None:
        self.history.append(event)
        for q in list(self.queues):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=5000)
        self.queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.queues.discard(q)


class Runtime:
    def __init__(self, cfg, env, bus: Bus, *, scenario: str = "", faults: float = 0.0):
        from ..resilience import FaultyEngine, FaultyEnvironment, ResilientEngine, ResilientEnvironment
        self.cfg = cfg
        self.bus = bus
        self.scenario = scenario
        cfg.home.mkdir(parents=True, exist_ok=True)
        self.meter = CostMeter(cfg.max_usd_per_incident, cfg.max_usd_per_day, cfg.home / "state" / "spend.json")
        engine = make_engine(cfg, self.meter)
        if faults:  # fault injection for evals: the agent's own dependencies fail at this rate
            engine, env = FaultyEngine(engine, faults), FaultyEnvironment(env, faults)
        self.raw_env = env
        self.env = ResilientEnvironment(env, self._retry_note)
        self.engine = ResilientEngine(engine, self._retry_note)
        self.policy = PolicyEngine()
        self.kill = KillSwitch(cfg.home, self._live)
        # Rate-limit memory (rollbacks/restarts per hour) survives agent restarts, so restarting the agent
        # cannot be used to reset Cedar's "1 rollback / 3 restarts per hour" limits.
        # Belongs to the system being operated (its state directory), not to the agent process.
        state_path = getattr(getattr(env, "state", None), "path", None) or cfg.state_dir
        self._history_path = Path(state_path) / "nightshift_action_history.json"
        self._memory_path = Path(state_path) / "nightshift_incident_memory.jsonl"  # NIGHTSHIFT's own past incidents
        try:
            self.history: dict = json.loads(self._history_path.read_text())
        except (OSError, ValueError):
            self.history = {}
        self.open_incident: asyncio.Task | None = None
        self.suppress_until = 0.0
        self.outcomes: list[dict] = []
        self.inbox_queue: list[dict] = []
        self._sender_times: dict[str, list[float]] = {}
        self.intake_dropped = 0
        self._drops_recorded = 0
        self._drops_unrecorded: list[dict] = []  # dropped intake not yet written to a trace (the next incident's)
        self.autonomy = self._load_autonomy()

    def _retry_note(self, what: str, attempt: int, exc: Exception) -> None:
        self.bus.publish({"seq": -1, "ts": round(time.time(), 3), "type": "retry", "live": True,
                          "data": {"call": what, "attempt": attempt, "error": f"{type(exc).__name__}: {exc}"[:200]}})

    def _live(self, type_: str, data: dict) -> None:
        self.bus.publish({"seq": -1, "ts": round(time.time(), 3), "type": type_, "data": data, "live": True})

    def _save_history(self) -> None:
        """Persist the hourly action counters (pruned to the last hour). Called the moment an action runs,
        not only when an incident ends, so a KILL or a crash mid-incident cannot reset Cedar's limits.
        The dict is pruned in place: the open incident holds a reference to it."""
        cutoff = time.time() - 3600
        for key in list(self.history):
            self.history[key] = [t for t in self.history[key] if t > cutoff]
        self._history_path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(self.history)
        try:  # atomic where the filesystem allows it (Windows bind mounts sometimes refuse the rename)
            tmp = self._history_path.with_suffix(".tmp")
            tmp.write_text(data)
            tmp.replace(self._history_path)
        except OSError:
            self._history_path.write_text(data)

    # ------------------------------------------------------------ incident memory
    MEMORY_DAYS = 7

    def _memory(self) -> list[dict]:
        cutoff = time.time() - self.MEMORY_DAYS * 86400
        try:
            rows = [json.loads(line) for line in self._memory_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (OSError, ValueError):
            return []
        return [r for r in rows if r.get("ts", 0) >= cutoff]

    def _recall(self, ctx, trace) -> None:
        """Advisory: has this cause been seen on this system before, and what fixed it? Shown to the planner, the
        report and the human as trusted evidence (NIGHTSHIFT's own records). It never changes a confidence."""
        past = self._memory()
        validated = [h for h in ctx.hypotheses if h.status == "validated"]
        lines = []
        for h in validated:
            same = [r for r in past if r.get("hypothesis") == h.id]
            if same:
                last = same[-1]
                fix = ", ".join(last.get("actions") or []) or "no action"
                lines.append(f"{h.id} ({h.title}) seen {len(same)} time(s) in {self.MEMORY_DAYS} days; last "
                             f"{int((time.time() - last['ts']) / 60)} min ago: {last.get('status')}, {fix}"
                             f"{' (verified)' if last.get('verified') else ''}")
            else:
                lines.append(f"{h.id} ({h.title}): no earlier incident with this cause in {self.MEMORY_DAYS} days")
        if not validated:
            lines.append(f"{len(past)} earlier incident(s) on this system in {self.MEMORY_DAYS} days; none matches a validated cause")
        item = ctx.evidence.add("incident memory (NIGHTSHIFT's own records)", True, "; ".join(lines),
                                {"matches": [r for r in past if r.get("hypothesis") in {h.id for h in validated}][-5:]})
        trace.emit("evidence", {**item.brief(), "data": item.data})

    def _remember_incident(self, ctx, outcome) -> None:
        best = next((h for h in sorted(ctx.hypotheses, key=lambda h: -h.confidence_pct) if h.status == "validated"), None)
        done = [a for a in ctx.actions if a.outcome == "done" and a.tool != "notify_oncall"]
        entry = {"ts": round(time.time(), 3), "incident": ctx.incident_id, "status": outcome.status,
                 "hypothesis": best.id if best else None, "title": best.title if best else None,
                 "actions": [f"{a.tool} {json.dumps({k: v for k, v in a.args.items() if k != 'body'})}" for a in done],
                 "verified": any(a.verified for a in done)}
        try:
            self._memory_path.parent.mkdir(parents=True, exist_ok=True)
            with self._memory_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
        except OSError:
            pass  # memory is advisory; failing to write it must not affect the incident

    PROMOTE_AFTER = 3

    def _ledger_path(self) -> Path:
        return self.cfg.home / "state" / "autonomy_ledger.json"

    def _load_autonomy(self) -> dict:
        """Earned-autonomy ladder (Azure SRE Agent's review→autonomous, GitLab's 'Earned Autonomy').
        Each action type has a level: auto | review. Cedar forbids `review` actions (the agent escalates with a
        proposal instead). A `review` action is promoted to `auto` after PROMOTE_AFTER verified successes."""
        try:
            return json.loads(self._ledger_path().read_text()).get("levels", {})
        except (OSError, ValueError):
            return {}

    def _update_ledger(self, ctx, trace) -> None:
        path = self._ledger_path()
        try:
            ledger = json.loads(path.read_text())
        except (OSError, ValueError):
            ledger = {"levels": {}, "verified_successes": {}}
        for rec in ctx.actions:
            if rec.verified:
                n = ledger["verified_successes"].get(rec.tool, 0) + 1
                ledger["verified_successes"][rec.tool] = n
                if ledger["levels"].get(rec.tool) == "review" and n >= self.PROMOTE_AFTER:
                    ledger["levels"][rec.tool] = "auto"
                    trace.emit("autonomy_promoted", {"tool": rec.tool, "verified_successes": n})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ledger, indent=1))
        self.autonomy = ledger["levels"]

    # ------------------------------------------------------------ incidents
    async def handle(self, alert: dict, intake: list[dict] | None = None) -> Outcome:
        incident_id = time.strftime("INC-%Y%m%d-%H%M%S", time.gmtime())
        run_id = f"{incident_id}{'-' + self.scenario if self.scenario else ''}"
        trace = TraceWriter(self.cfg.traces_dir / f"{run_id}.jsonl", self.cfg.home, {
            "run": run_id, "engine": self.engine.name, "planner_model": self.engine.planner_model,
            "extractor_model": self.engine.extractor_model, "environment": self.env.kind,
            "policy_engine": self.policy.engine, "commit_delay_s": self.cfg.commit_delay_s,
            "scenario": self.scenario or None})
        trace.subscribe(self.bus.publish)
        self.kill.set_emitter(lambda t, d: trace.emit(t, d))
        self.meter.start_incident()
        trace.emit("incident_opened", {"incident": incident_id, "alert": alert, "engine": self.engine.name,
                                       "planner_model": self.engine.planner_model,
                                       "extractor_model": self.engine.extractor_model})
        self._record_drops(trace)  # messages the intake bounds dropped since the last incident, on the record
        try:
            trace.emit("slo_history", {"series": (await self.env.sli_series(180))[-180:]})
        except Exception:
            pass
        taint = TaintTracker()
        # The on-call allowlist is configuration, trusted whether or not evidence collection works: when the
        # system cannot be observed, paging the human is the one thing that must still be allowed.
        taint.attest(self.cfg.oncall_email, "on-call allowlist (config)")
        make_ctx = (lambda ev, hyps: IncidentContext(incident_id, self.env, self.cfg, trace, self.policy, taint,
                                                     self.kill, ev, hyps, self.autonomy, history=self.history,
                                                     persist_history=self._save_history))
        try:
            blind_reason = ""
            try:
                ctx = await prepare(make_ctx, self.env, self.engine, taint, self.cfg, trace, alert, intake)
            except (asyncio.CancelledError, Killed):
                raise
            except Exception as exc:  # cannot observe the system: degrade to "change nothing, page a human"
                from .evidence import Evidence
                blind_reason = f"{type(exc).__name__}: {exc}"[:200]
                ev = Evidence(opened_at=time.time(), onset=None)
                ev.add("platform", True, f"evidence collection failed after retries: {blind_reason}")
                ctx = make_ctx(ev, [])
            if blind_reason:
                outcome = await run_blind(ctx, alert, blind_reason)
            else:
                self._recall(ctx, trace)
                outcome = await run_incident(ctx, self.engine, alert)
                self._remember_incident(ctx, outcome)
            self._update_ledger(ctx, trace)
            self._save_history()
        except asyncio.CancelledError:
            trace.emit("incident_closed", {"status": "killed", "summary": f"stopped by kill switch ({self.kill.reason})"})
            outcome = Outcome("killed", self.kill.reason)
        finally:
            trace.emit("spend", {"incident_usd": self.meter.incident_usd, "day_usd": self.meter.day_usd,
                                 "model_calls": self.meter.calls})
            trace.close()
            self.kill.set_emitter(self._live)
        self.outcomes.append({"incident": incident_id, "status": outcome.status, "seconds": outcome.seconds,
                              "trace": str(trace.path)})
        return outcome

    # ------------------------------------------------------------ main loop
    BLIND_POLLS = 15  # ~30 s of failed SLO reads: page a human, the agent must never go deaf silently

    async def _run_alert(self, alert: dict, intake: list[dict]) -> Outcome:
        self.open_incident = asyncio.create_task(self.handle(alert, intake))
        self.kill.guard(self.open_incident)
        try:
            return await asyncio.shield(self.open_incident)
        except asyncio.CancelledError:
            return Outcome("killed", self.kill.reason)

    async def watch(self, once: bool = False, timeout: float | None = None) -> Outcome | None:
        """Poll the SLO every 2 s; open at most one incident at a time. With once=True, return after one.

        Re-paging: after a resolved incident the SLO is not re-paged for 90 s (recovery settles); after an
        escalation, for 10 minutes (a human owns it now), unless the error rate gets materially worse than
        when it was paged (at least double and 10 points higher), which opens a fresh incident at once.
        If the SLO cannot be read for ~30 s, a human is paged (the incident runs blind: it changes nothing)."""
        start = time.time()
        blind, last_page_rate = 0, 0.0
        while not self.kill.killed.is_set():
            busy = bool(self.open_incident and not self.open_incident.done())
            try:
                sample = burn_rates(await self.env.sli_series(90))
                blind = 0
            except Exception as exc:
                sample, blind = None, blind + 1
                self._live("watcher_error", {"error": f"{type(exc).__name__}: {exc}"[:200], "failed_reads": blind})
                if blind == self.BLIND_POLLS and not busy:
                    outcome = await self._run_alert({"title": f"NIGHTSHIFT cannot read the SLO ({blind} failed reads "
                                                              "in a row): on-call is blind", "source": "watchdog",
                                                     "fingerprint": "slo-unreadable"}, [])
                    if once:
                        return outcome
            if sample is not None:
                try:
                    self._live("slo_sample", sample.__dict__)
                    suppressed = time.time() < self.suppress_until
                    worse = suppressed and last_page_rate > 0 and \
                        sample.error_rate_long >= max(2 * last_page_rate, last_page_rate + 0.10)
                    if not busy and (not suppressed or worse) and should_page(sample):
                        alert = alert_from(sample)
                        if worse:
                            alert["title"] = f"WORSE since the last page ({last_page_rate:.0%} → " \
                                             f"{sample.error_rate_long:.0%}): {alert['title']}"
                        self._live("alert_fired", alert)
                        last_page_rate = sample.error_rate_long
                        outcome = await self._run_alert(alert, self._drain_inbox())
                        self.suppress_until = time.time() + (90 if outcome.status == "resolved" else 600)
                        if once:
                            return outcome
                    elif not busy and self.inbox_queue and sample.burn_short < 1:
                        # A message arrived while the service is healthy: triage it as its own small incident.
                        # It can only be recorded and dismissed (or escalated if measurements disagree).
                        doc = self.inbox_queue.pop(0)
                        await self._run_alert({"title": f"message received: {doc['source']}",
                                               "fingerprint": "intake", "source": "intake"}, [doc])
                except Exception as exc:
                    self._live("watcher_error", {"error": f"{type(exc).__name__}: {exc}"[:200]})
            if timeout and time.time() - start > timeout:
                return None
            await asyncio.sleep(2)
        return None

    async def watch_inbox(self, mailpit_url: str, poll_s: float = 5.0) -> None:
        """The on-call inbox: every email to the on-call address becomes UNTRUSTED intake. Messages never
        open remediation on their own — with the service healthy they are triaged, recorded and dismissed;
        during an incident they are attached as evidence."""
        import httpx
        seen: set[str] = set()
        started = time.time()
        async with httpx.AsyncClient(timeout=5.0) as http:
            while not self.kill.killed.is_set():
                try:
                    listing = (await http.get(f"{mailpit_url}/api/v1/messages", params={"limit": 50})).json()
                    for m in reversed(listing.get("messages", [])):
                        if m["ID"] in seen:
                            continue
                        seen.add(m["ID"])
                        sender = (m.get("From") or {}).get("Address", "").lower()
                        to = [t.get("Address", "").lower() for t in m.get("To") or []]
                        if (sender.startswith("nightshift@") or self.cfg.oncall_email.lower() not in to
                                or m.get("Subject", "").strip().upper() == "STOP"
                                or _ts(m.get("Created", "")) < started - 1):
                            continue
                        full = (await http.get(f"{mailpit_url}/api/v1/message/{m['ID']}")).json()
                        text = (f"From: {sender}\nSubject: {m.get('Subject', '')}\n\n{full.get('Text', '')}\n"
                                f"{full.get('HTML', '')}")
                        # The subject becomes part of a label the planner and the terminal see: it is
                        # sanitised (tags, bidi, zero-width, ANSI, control characters) and kept short.
                        subject = " ".join(sanitize(m.get("Subject", "")).text.split())
                        sender_label = sanitize(sender).text[:80]
                        self.enqueue_intake({"source": f"email from {sender_label}: {subject[:60]}", "text": text},
                                            sender, subject)
                except Exception as exc:
                    self._live("watcher_error", {"error": f"inbox: {type(exc).__name__}: {exc}"[:200]})
                await asyncio.sleep(poll_s)

    # Intake is bounded: anyone can email on-call, and an inbox flood must not delay a real incident.
    MAX_QUEUED = 20            # messages waiting; beyond this, new ones are dropped and counted
    MAX_PER_SENDER = 3         # per sender per 10 minutes
    MAX_DOCS_PER_INCIDENT = 5  # read with an incident (the newest); the rest are counted, not read

    def enqueue_intake(self, doc: dict, sender: str, subject: str = "") -> bool:
        now = time.time()
        recent = [t for t in self._sender_times.get(sender, []) if now - t < 600]
        reason = ("queue full" if len(self.inbox_queue) >= self.MAX_QUEUED else
                  f"more than {self.MAX_PER_SENDER} messages from this sender in 10 minutes"
                  if len(recent) >= self.MAX_PER_SENDER else "")
        if reason:
            self.intake_dropped += 1
            self._note_drop({"from": sender[:80], "subject": (subject or doc.get("source", ""))[:120], "reason": reason})
            return False
        self._sender_times[sender] = recent + [now]
        self.inbox_queue.append(doc)
        self._live("intake_received", {"from": sender[:80], "subject": (subject or doc["source"])[:120]})
        return True

    def _drain_inbox(self) -> list[dict]:
        """Documents dropped into .nightshift/inbox (emails to on-call, tickets, transcripts): untrusted intake.
        At most MAX_DOCS_PER_INCIDENT are read with an incident (the newest); the others are counted."""
        inbox = self.cfg.home / "inbox"
        docs, self.inbox_queue = list(self.inbox_queue), []
        if inbox.exists():
            for path in sorted(inbox.iterdir()):
                if path.is_file():
                    docs.append({"source": f"inbox/{path.name}", "text": path.read_text(encoding="utf-8", errors="replace")})
                    done = inbox / "processed"
                    done.mkdir(exist_ok=True)
                    path.replace(done / path.name)
        if len(docs) > self.MAX_DOCS_PER_INCIDENT:
            extra = len(docs) - self.MAX_DOCS_PER_INCIDENT
            self.intake_dropped += extra
            for doc in docs[:extra]:
                self._note_drop({"from": "inbox", "subject": doc["source"][:120],
                                 "reason": "not read with this incident (more than the per-incident limit, the newest are read)"})
            docs = docs[-self.MAX_DOCS_PER_INCIDENT:]
        return docs

    MAX_DROP_NOTES = 50  # per trace; beyond this only the count is kept

    def _note_drop(self, note: dict) -> None:
        """Show a dropped message live, and keep it for the next incident's trace, so a flood is on the record."""
        self._live("intake_dropped", {**note, "dropped_total": self.intake_dropped})
        if len(self._drops_unrecorded) < self.MAX_DROP_NOTES:
            self._drops_unrecorded.append({**note, "at": round(time.time(), 3)})

    def _record_drops(self, trace) -> None:
        if self.intake_dropped and (self._drops_unrecorded or self.intake_dropped > self._drops_recorded):
            trace.emit("intake_dropped", {"dropped_since_last_incident": self.intake_dropped - self._drops_recorded,
                                          "dropped_total": self.intake_dropped, "messages": self._drops_unrecorded})
            self._drops_recorded, self._drops_unrecorded = self.intake_dropped, []
