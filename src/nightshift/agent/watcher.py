"""SLO burn-rate alerting (Google SRE Workbook, "Alerting on SLOs").

Multi-window, multi-burn-rate: page only when BOTH a long and a short window burn the error budget
fast. The short window makes the alert reset quickly once fixed; the long window stops one bad second
from paging anyone.

Real-world parameters for a 99.9% SLO are 14.4× over 1h with a 5m confirmation window. For the
sandbox demo the windows are compressed to 60s / 10s with the same 14.4× threshold and a 99% SLO —
the shape of the rule is identical, only the clock is faster. Paging is decided by this code, never
by a model.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

SLO = 0.99
BUDGET = 1 - SLO
PAGE_BURN = 14.4
LONG_S, SHORT_S = 60, 10
MIN_REQUESTS = 40


@dataclass
class Sample:
    ts: float
    burn_long: float
    burn_short: float
    error_rate_long: float
    error_rate_short: float
    requests_long: int


def burn_rates(series: list[list[int]], now: float | None = None) -> Sample:
    now = now or time.time()

    def window(seconds: int):
        rows = [c for c in series if now - seconds <= c[0] < now]
        ok = sum(c[1] for c in rows)
        failed = sum(c[2] for c in rows)
        total = ok + failed
        return (failed / total if total else 0.0), total

    rl, nl = window(LONG_S)
    rs, _ = window(SHORT_S)
    return Sample(now, round(rl / BUDGET, 1), round(rs / BUDGET, 1), round(rl, 4), round(rs, 4), nl)


def should_page(s: Sample) -> bool:
    return s.requests_long >= MIN_REQUESTS and s.burn_long >= PAGE_BURN and s.burn_short >= PAGE_BURN


def alert_from(s: Sample) -> dict:
    return {"title": f"SLO burn: customer error rate {s.error_rate_long:.0%} (burning budget {s.burn_long}× "
                     f"over {LONG_S}s, {s.burn_short}× over {SHORT_S}s)",
            "fingerprint": "shopfront-availability-slo", "slo": SLO, "burn_long": s.burn_long,
            "burn_short": s.burn_short, "error_rate": s.error_rate_long, "fired_at": round(s.ts, 3),
            "rule": f"page when burn ≥ {PAGE_BURN}× over {LONG_S}s AND {SHORT_S}s (SRE Workbook, compressed for the sandbox)"}
