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
from .incident import Outcome, prepare, run_incident
from .killswitch import KillSwitch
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
        self.history: dict = {}
        self.open_incident: asyncio.Task | None = None
        self.suppress_until = 0.0
        self.outcomes: list[dict] = []
        self.autonomy = self._load_autonomy()

    def _retry_note(self, what: str, attempt: int, exc: Exception) -> None:
        self.bus.publish({"seq": -1, "ts": round(time.time(), 3), "type": "retry", "live": True,
                          "data": {"call": what, "attempt": attempt, "error": f"{type(exc).__name__}: {exc}"[:200]}})

    def _live(self, type_: str, data: dict) -> None:
        self.bus.publish({"seq": -1, "ts": round(time.time(), 3), "type": type_, "data": data, "live": True})

    def _load_autonomy(self) -> dict:
        """Earned-autonomy ladder: per-action level, promoted by verified successes (see ledger)."""
        path = self.cfg.home / "state" / "autonomy_ledger.json"
        try:
            return json.loads(path.read_text()).get("levels", {})
        except (OSError, ValueError):
            return {}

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
        try:
            ctx = await prepare(
                lambda ev, hyps: IncidentContext(incident_id, self.env, self.cfg, trace, self.policy, taint,
                                                 self.kill, ev, hyps, self.autonomy, history=self.history),
                self.env, self.engine, taint, self.cfg, trace, alert, intake)
            outcome = await run_incident(ctx, self.engine, alert)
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
            except Exception as exc:
                self._live("watcher_error", {"error": f"{type(exc).__name__}: {exc}"})
            if timeout and time.time() - start > timeout:
                return None
            await asyncio.sleep(2)
        return None

    def _drain_inbox(self) -> list[dict]:
        """Documents dropped into .nightshift/inbox (emails to on-call, tickets, transcripts): untrusted intake."""
        inbox = self.cfg.home / "inbox"
        docs = []
        if inbox.exists():
            for path in sorted(inbox.iterdir()):
                if path.is_file():
                    docs.append({"source": f"inbox/{path.name}", "text": path.read_text(encoding="utf-8", errors="replace")})
                    done = inbox / "processed"
                    done.mkdir(exist_ok=True)
                    path.replace(done / path.name)
        return docs
