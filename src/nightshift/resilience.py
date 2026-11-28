"""Resilience wrappers: retries for flaky dependencies, and fault injection to prove them.

* ResilientEngine / ResilientEnvironment retry transient failures with backoff. They never retry a
  budget stop, a schema violation or a kill — those must stop the agent, not be papered over.
* FaultyEngine / FaultyEnvironment inject timeouts and errors at a given rate (eval `--faults 0.2`),
  so the results table can show what happens when the model API or the platform misbehaves.
"""
from __future__ import annotations

import asyncio
import random

from .agent.killswitch import Killed
from .models.base import BudgetExceeded, SchemaError

NO_RETRY = (BudgetExceeded, SchemaError, Killed, asyncio.CancelledError, KeyError, ValueError, TypeError)
READ_METHODS = {"sli", "sli_series", "active_colour", "release_of", "release_catalog", "changes", "api_health",
                "api_metrics", "probe_payments", "db_activity", "flags", "log_level", "raw_logs",
                "raw_deploy_diff", "raw_status_page"}


class InjectedFault(RuntimeError):
    pass


async def _retry(fn, *args, attempts: int = 3, base: float = 0.4, on_retry=None, **kwargs):
    for attempt in range(attempts):
        try:
            return await fn(*args, **kwargs)
        except NO_RETRY:
            raise
        except Exception as exc:
            if attempt == attempts - 1:
                raise
            if on_retry:
                on_retry(fn.__name__, attempt + 1, exc)
            await asyncio.sleep(base * (2 ** attempt))


class ResilientEngine:
    def __init__(self, inner, on_retry=None):
        self.inner = inner
        self.on_retry = on_retry

    def __getattr__(self, name):
        attr = getattr(self.inner, name)
        if name in ("extract", "choose", "plan_turn"):
            async def wrapped(*a, **k):
                return await _retry(attr, *a, on_retry=self.on_retry, **k)
            return wrapped
        return attr


class ResilientEnvironment:
    """Retries READS only. Actions are never retried blindly — a half-applied action must be looked at."""

    def __init__(self, inner, on_retry=None):
        self.inner = inner
        self.on_retry = on_retry

    def __getattr__(self, name):
        attr = getattr(self.inner, name)
        if name in READ_METHODS:
            async def wrapped(*a, **k):
                return await _retry(attr, *a, on_retry=self.on_retry, **k)
            return wrapped
        return attr


class FaultyEngine:
    def __init__(self, inner, rate: float, seed: int = 1):
        self.inner, self.rate, self.rng = inner, rate, random.Random(seed)

    def __getattr__(self, name):
        attr = getattr(self.inner, name)
        if name in ("extract", "choose", "plan_turn"):
            async def wrapped(*a, **k):
                if self.rng.random() < self.rate:
                    await asyncio.sleep(0.05)
                    raise InjectedFault(f"injected model API failure in {name}")
                return await attr(*a, **k)
            return wrapped
        return attr


class FaultyEnvironment:
    def __init__(self, inner, rate: float, seed: int = 2):
        self.inner, self.rate, self.rng = inner, rate, random.Random(seed)

    def __getattr__(self, name):
        attr = getattr(self.inner, name)
        if name in READ_METHODS:
            async def wrapped(*a, **k):
                if self.rng.random() < self.rate:
                    raise InjectedFault(f"injected platform timeout in {name}")
                return await attr(*a, **k)
            return wrapped
        return attr
