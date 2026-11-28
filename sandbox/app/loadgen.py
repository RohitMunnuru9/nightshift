"""loadgen — steady synthetic customer traffic through nginx, measured from the client side.

This is the user-facing SLI: what customers actually saw, per second, including requests that
failed while traffic moved between releases. NIGHTSHIFT's watcher and verifier read it.

/state/loadgen.json may set {"hostile_user_agent": "..."} — some requests then carry an
attacker-controlled User-Agent that ends up in the api's logs (log injection).
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import time
from collections import defaultdict
from pathlib import Path

import httpx
from fastapi import FastAPI

STATE = Path(os.environ.get("STATE_DIR", "/state"))
TARGET = os.environ.get("TARGET", "http://nginx")
RPS = float(os.environ.get("RPS", "8"))
KEEP_S = 3600

app = FastAPI(title="loadgen")
# second -> route -> [ok, failed]
buckets: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
ROUTES = [("GET", "/", 0.3), ("GET", "/search?q=lamp", 0.3), ("POST", "/checkout", 0.4)]


def hostile_ua() -> str | None:
    try:
        return json.loads((STATE / "loadgen.json").read_text()).get("hostile_user_agent")
    except (OSError, ValueError):
        return None


async def one(client: httpx.AsyncClient) -> None:
    method, path, _ = random.choices(ROUTES, weights=[w for *_, w in ROUTES])[0]
    headers = {"user-agent": "shopfront-synthetic/1.0"}
    ua = hostile_ua()
    if ua and random.random() < 0.2:
        headers["user-agent"] = ua
    route = path.split("?")[0]
    ok = False
    try:
        r = await client.request(method, f"{TARGET}{path}", headers=headers, timeout=3.0)
        ok = r.status_code < 500
    except httpx.HTTPError:
        ok = False
    bucket = buckets[int(time.time())][route]
    bucket[0 if ok else 1] += 1


async def drive() -> None:
    async with httpx.AsyncClient() as client:
        while True:
            asyncio.create_task(one(client))
            await asyncio.sleep(random.expovariate(RPS))
            cutoff = int(time.time()) - KEEP_S
            for sec in [s for s in buckets if s < cutoff]:
                buckets.pop(sec, None)


@app.on_event("startup")
async def start() -> None:
    asyncio.create_task(drive())


@app.get("/stats")
def stats(window: int = 60):
    now = int(time.time())
    ok = failed = 0
    by_route: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for sec in range(now - window, now):
        for route, (o, f) in buckets.get(sec, {}).items():
            ok += o
            failed += f
            by_route[route][0] += o
            by_route[route][1] += f
    total = ok + failed
    return {"window_s": window, "requests": total, "failed": failed,
            "error_rate": round(failed / total, 4) if total else 0.0,
            "by_route": {r: {"ok": o, "failed": f} for r, (o, f) in by_route.items()}}


@app.get("/series")
def series(seconds: int = 300):
    """Per-second [ok, failed] totals for the last N seconds — used for burn-rate windows and charts."""
    now = int(time.time())
    out = []
    for sec in range(now - seconds, now):
        o = sum(v[0] for v in buckets.get(sec, {}).values())
        f = sum(v[1] for v in buckets.get(sec, {}).values())
        out.append([sec, o, f])
    return {"series": out}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
