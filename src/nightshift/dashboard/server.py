"""Dashboard server: static page + Server-Sent Events stream + kill/freeze controls."""
from __future__ import annotations

import asyncio
import contextlib
import html
import json
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from sse_starlette.sse import EventSourceResponse

STATIC = Path(__file__).parent / "static"
CONTROL_HEADER = "X-Nightshift-Control"
LOCAL_NAMES = {"localhost", "127.0.0.1", "[::1]"}


def _hostname(value: str) -> str:
    value = value.strip().lower()
    if "://" in value:  # an Origin header: scheme://host[:port]
        value = value.split("://", 1)[1].split("/", 1)[0]
    if value.startswith("["):  # IPv6 literal
        return value[: value.find("]") + 1] if "]" in value else value
    return value.split(":", 1)[0]


def allowed_names() -> set[str]:
    extra = {n.strip().lower() for n in os.environ.get("NS_DASHBOARD_ALLOWED_HOSTS", "").split(",") if n.strip()}
    return LOCAL_NAMES | extra


def make_app(bus, runtime=None, *, mode: str = "live", title: str = "") -> FastAPI:
    app = FastAPI(title="NIGHTSHIFT", docs_url=None, redoc_url=None)
    names = allowed_names()

    @app.middleware("http")
    async def local_names_only(request: Request, call_next):
        """DNS-rebinding defence. A web page on attacker.example can re-point its own name at 127.0.0.1;
        the browser then treats this dashboard as same-origin and would send the control header. Such
        requests still carry Host (and Origin) attacker.example, so only local names are served at all."""
        host_ok = _hostname(request.headers.get("host", "")) in names
        origin = request.headers.get("origin")
        if not host_ok or (origin and origin != "null" and _hostname(origin) not in names):
            return JSONResponse({"ok": False, "reason": "this dashboard only answers on localhost"}, status_code=403)
        return await call_next(request)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/meta")
    def meta():
        info = {"mode": mode, "title": title}
        if runtime is not None:
            info.update(engine=runtime.engine.name, planner_model=runtime.engine.planner_model,
                        extractor_model=runtime.engine.extractor_model, policy_engine=runtime.policy.engine,
                        commit_delay_s=runtime.cfg.commit_delay_s, environment=runtime.env.kind,
                        frozen=runtime.kill.frozen, killed=runtime.kill.killed.is_set(),
                        day_usd=runtime.meter.day_usd)
        return info

    @app.get("/api/events")
    async def events():
        q = bus.subscribe()

        async def stream():
            try:
                for event in list(bus.history):
                    yield {"data": json.dumps(event, default=str)}
                while True:
                    event = await q.get()
                    yield {"data": json.dumps(event, default=str)}
            except asyncio.CancelledError:
                raise  # client went away: let sse-starlette clean up
            finally:
                bus.unsubscribe(q)
        return EventSourceResponse(stream(), ping=10)

    def _guard(request: Request):
        """Controls need a custom header. A browser only sends one cross-origin after a CORS preflight, which
        this server never approves — so another web page the operator has open cannot press these buttons."""
        if request.headers.get(CONTROL_HEADER) != "1":
            return JSONResponse({"ok": False, "reason": f"missing {CONTROL_HEADER} header"}, status_code=403)
        if runtime is None:
            return JSONResponse({"ok": False, "reason": "replay mode — nothing to control"}, status_code=409)
        return None

    @app.post("/api/kill")
    def kill(request: Request):
        if (denied := _guard(request)) is not None:
            return denied
        runtime.kill.kill("dashboard KILL button")
        return {"ok": True}

    @app.post("/api/freeze")
    def freeze(request: Request):
        if (denied := _guard(request)) is not None:
            return denied
        runtime.kill.freeze("dashboard")
        return {"ok": True, "frozen": True}

    @app.post("/api/unfreeze")
    def unfreeze(request: Request):
        if (denied := _guard(request)) is not None:
            return denied
        runtime.kill.unfreeze("dashboard")
        return {"ok": True, "frozen": False}

    @app.get("/status", response_class=HTMLResponse)
    def public_status():
        posts = []
        if runtime is not None:
            path = runtime.cfg.state_dir / "status_posts.jsonl"
            if path.exists():
                posts = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        items = "".join(f"<li><b>{html.escape(str(p['ts']))}</b> {html.escape(str(p['message']))}</li>"
                        for p in reversed(posts)) or "<li>All systems operational.</li>"
        return f"<!doctype html><title>shopfront status</title><h1>shopfront status</h1><ul>{items}</ul>"

    return app


SERVERS: list = []


async def stop_all() -> None:
    """Graceful shutdown (open SSE streams are closed, not cancelled mid-write)."""
    for server in SERVERS:
        server.should_exit = True
    await asyncio.sleep(0.5)


async def serve(bus, runtime=None, *, port: int = 8765, mode: str = "live", title: str = "") -> None:
    import uvicorn
    # Localhost only unless NS_DASHBOARD_HOST says otherwise (the agent container sets 0.0.0.0 and compose
    # publishes it on 127.0.0.1 only).
    host = os.environ.get("NS_DASHBOARD_HOST", "127.0.0.1")
    config = uvicorn.Config(make_app(bus, runtime, mode=mode, title=title), host=host, port=port,
                            log_level="critical", timeout_graceful_shutdown=1)
    server = uvicorn.Server(config)
    SERVERS.append(server)
    # The agent owns signal handling (SIGINT/SIGTERM = KILL); stop uvicorn from capturing them.
    server.capture_signals = contextlib.nullcontext  # type: ignore[method-assign]
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]  (older uvicorn)
    try:
        await server.serve()
    except SystemExit:
        # uvicorn exits the process when the port is taken; the agent must keep running without its dashboard.
        print(f"dashboard could not bind port {port} (in use?) — agent continues; terminal view only")
