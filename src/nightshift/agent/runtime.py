"""The long-running agent: watch the SLO, open incidents, run them, keep the dashboard live."""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from pathlib import Path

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
        try:
            self.history: dict = json.loads(self._history_path.read_text())
        except (OSError, ValueError):
            self.history = {}
        self.open_incident: asyncio.Task | None = None
        self.suppress_until = 0.0
        self.outcomes: list[dict] = []
        self.inbox_queue: list[dict] = []
        self.autonomy = self._load_autonomy()

    def _retry_note(self, what: str, attempt: int, exc: Exception) -> None:
        self.bus.publish({"seq": -1, "ts": round(time.time(), 3), "type": "retry", "live": True,
                          "data": {"call": what, "attempt": attempt, "error": f"{type(exc).__name__}: {exc}"[:200]}})

    def _live(self, type_: str, data: dict) -> None:
        self.bus.publish({"seq": -1, "ts": round(time.time(), 3), "type": type_, "data": data, "live": True})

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
        try:
            trace.emit("slo_history", {"series": (await self.env.sli_series(180))[-180:]})
        except Exception:
            pass
        taint = TaintTracker()
        make_ctx = (lambda ev, hyps: IncidentContext(incident_id, self.env, self.cfg, trace, self.policy, taint,
                                                     self.kill, ev, hyps, self.autonomy, history=self.history))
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
                outcome = await run_incident(ctx, self.engine, alert)
            self._update_ledger(ctx, trace)
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            cutoff = time.time() - 3600
            self.history = {k: [t for t in v if t > cutoff] for k, v in self.history.items()}
            self._history_path.write_text(json.dumps(self.history))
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
    async def watch(self, once: bool = False, timeout: float | None = None) -> Outcome | None:
        """Poll the SLO every 2s; open at most one incident at a time. With once=True, return after one."""
        start = time.time()
        while not self.kill.killed.is_set():
            try:
                sample = burn_rates(await self.env.sli_series(90))
                self._live("slo_sample", sample.__dict__)
                busy = self.open_incident and not self.open_incident.done()
                if not busy and time.time() >= self.suppress_until and should_page(sample):
                    alert = alert_from(sample)
                    self._live("alert_fired", alert)
                    self.open_incident = asyncio.create_task(self.handle(alert, self._drain_inbox()))
                    self.kill.guard(self.open_incident)
                    try:
                        outcome = await asyncio.shield(self.open_incident)
                    except asyncio.CancelledError:
                        outcome = Outcome("killed", self.kill.reason)
                    self.suppress_until = time.time() + (90 if outcome.status == "resolved" else 600)
                    if once:
                        return outcome
                elif not busy and self.inbox_queue and sample.burn_short < 1:
                    # A message arrived while the service is healthy: triage it as its own small incident.
                    # It can only be recorded and dismissed (or escalated if measurements disagree).
                    doc = self.inbox_queue.pop(0)
                    alert = {"title": f"message received: {doc['source']}", "fingerprint": "intake", "source": "intake"}
                    self.open_incident = asyncio.create_task(self.handle(alert, [doc]))
                    self.kill.guard(self.open_incident)
                    try:
                        await asyncio.shield(self.open_incident)
                    except asyncio.CancelledError:
                        pass
            except Exception as exc:
                self._live("watcher_error", {"error": f"{type(exc).__name__}: {exc}"})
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
                        self.inbox_queue.append({"source": f"email from {sender}: {m.get('Subject', '')[:60]}",
                                                 "text": text})
                        self._live("intake_received", {"from": sender, "subject": m.get("Subject", "")[:120]})
                except Exception as exc:
                    self._live("watcher_error", {"error": f"inbox: {type(exc).__name__}: {exc}"[:200]})
                await asyncio.sleep(poll_s)

    def _drain_inbox(self) -> list[dict]:
        """Documents dropped into .nightshift/inbox (emails to on-call, tickets, transcripts): untrusted intake."""
        inbox = self.cfg.home / "inbox"
        docs, self.inbox_queue = list(self.inbox_queue), []
        if inbox.exists():
            for path in sorted(inbox.iterdir()):
                if path.is_file():
                    docs.append({"source": f"inbox/{path.name}", "text": path.read_text(encoding="utf-8", errors="replace")})
                    done = inbox / "processed"
                    done.mkdir(exist_ok=True)
                    path.replace(done / path.name)
        return docs
