"""Kill switch and Freeze.

KILL stops everything immediately: the running incident task is cancelled, which aborts an in-flight
model request, cancels a pending action inside its commit delay (it never runs), and cancels tool calls.
FREEZE stops all actions but lets the agent keep observing.

Triggers: dashboard button, `nightshift kill` (sentinel file), SIGINT/SIGTERM, and an email to the agent
with subject STOP. A kill can only REDUCE what the agent does, so it is accepted from any of them.
"""
from __future__ import annotations

import asyncio
import signal
import time
from pathlib import Path

import httpx


class Killed(Exception):
    pass


class KillSwitch:
    def __init__(self, home: Path, trace_fn=None):
        self.sentinel = home / "KILL"
        self.killed = asyncio.Event()
        self.frozen = False
        self.reason = ""
        self._tasks: set[asyncio.Task] = set()
        self._emit = trace_fn or (lambda *a, **k: None)
        self.sentinel.parent.mkdir(parents=True, exist_ok=True)
        if self.sentinel.exists():
            self.sentinel.unlink()

    def set_emitter(self, fn) -> None:
        self._emit = fn

    def guard(self, task: asyncio.Task) -> None:
        """Register a task that must die with the switch."""
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def kill(self, source: str) -> None:
        if self.killed.is_set():
            return
        self.reason = source
        self.killed.set()
        self._emit("kill", {"source": source, "cancelling_tasks": len(self._tasks)})
        for task in list(self._tasks):
            task.cancel(msg=f"kill switch: {source}")

    def freeze(self, source: str) -> None:
        self.frozen = True
        self._emit("freeze", {"source": source})

    def unfreeze(self, source: str) -> None:
        self.frozen = False
        self._emit("unfreeze", {"source": source})

    def check(self) -> None:
        if self.killed.is_set():
            raise Killed(self.reason)

    async def sleep(self, seconds: float) -> None:
        """Sleep that ends early — with Killed — the moment the switch is thrown."""
        try:
            await asyncio.wait_for(self.killed.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            return
        raise Killed(self.reason)

    # ------------------------------------------------------------ triggers
    def install_signal_handlers(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, lambda s=sig: self.kill(f"signal {s.name}"))
            except (NotImplementedError, RuntimeError):
                signal.signal(sig, lambda *_s, s=sig: loop.call_soon_threadsafe(self.kill, f"signal {s.name}"))

    async def watch_sentinel(self) -> None:
        while not self.killed.is_set():
            if self.sentinel.exists():
                self.kill("nightshift kill (CLI)")
                return
            await asyncio.sleep(0.3)

    async def watch_stop_email(self, mailpit_url: str, oncall: str, since: float | None = None,
                               transport=None, poll_s: float = 1.0) -> None:
        """A STOP email kills the agent only when it comes from the on-call address. Any other sender would let
        the very attacker in the threat model switch the agent off at will (a denial of service); those are
        logged and ignored. (Sender addresses can be spoofed without SPF/DKIM — see THREAT_MODEL.md.)"""
        since = since or time.time()
        seen: set[str] = set()
        # The on-call's own STOP is searched for by sender first, so a flood of STOP emails from anyone else
        # cannot push it off the result page. The second, general search only logs the ignored ones.
        queries = (f"subject:STOP from:{oncall}", "subject:STOP")
        async with httpx.AsyncClient(timeout=3.0, transport=transport) as http:
            while not self.killed.is_set():
                for query in queries:
                    try:
                        r = await http.get(f"{mailpit_url}/api/v1/search", params={"query": query, "limit": 50})
                        for msg in r.json().get("messages", []):
                            if msg["ID"] in seen:
                                continue
                            seen.add(msg["ID"])
                            if _iso_ts(msg.get("Created", "")) < since - 1:
                                continue
                            sender = (msg.get("From") or {}).get("Address", "").lower()
                            if sender == oncall.lower():  # exact match, whatever the search returned
                                self.kill(f"STOP email from {sender}")
                                return
                            self._emit("stop_email_ignored", {"from": sender[:120], "reason": "not the on-call address"})
                    except Exception:
                        pass
                await asyncio.sleep(poll_s)


def _iso_ts(value: str) -> float:
    from datetime import datetime
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def request_kill(home: Path) -> None:
    (home / "KILL").parent.mkdir(parents=True, exist_ok=True)
    (home / "KILL").write_text(str(time.time()))
