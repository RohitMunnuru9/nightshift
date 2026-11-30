"""The interface between NIGHTSHIFT and the system it is on call for.

Two implementations share it:
  * DockerEnvironment — the real sandbox (compose.yaml): real containers, real nginx reloads,
    real Postgres, real disk, real traffic.
  * SimEnvironment — a deterministic in-process model of the same stack, for unit tests, CI and
    fast offline evals. Results from it are always labelled "sim" — never passed off as the real thing.

Every method documents whether what it returns is TRUSTED (measured or written by platform code)
or UNTRUSTED (text an attacker could influence). The agent's firewall relies on that labelling.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

SERVICES = ("nginx", "api_blue", "api_green", "worker", "payments", "postgres", "redis", "loadgen")

# Static dependency graph: edges point from a service to what it depends on.
# Used by the causal check — a cause must be UPSTREAM (a dependency) of where the symptom shows.
# Which component serves each customer-facing route (the load generator's routes).
ROUTE_OWNER: dict[str, str] = {"/": "api", "/search": "api", "/checkout": "api"}

DEPENDS_ON: dict[str, tuple[str, ...]] = {
    "edge": ("nginx",),
    "nginx": ("api",),
    "api": ("postgres", "redis", "payments", "disk"),
    "worker": ("postgres", "redis"),
    "payments": (),
    "postgres": (),
    "redis": (),
    "disk": (),
}


@dataclass
class SLI:
    """User-facing service level indicator measured by the load generator (TRUSTED)."""
    window_s: int
    requests: int
    failed: int
    error_rate: float
    by_route: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass
class ActionResult:
    ok: bool
    detail: str
    data: dict = field(default_factory=dict)


class Environment(Protocol):
    kind: str  # "docker" | "sim"

    # ---------- observation: TRUSTED ----------
    async def sli(self, window: int = 60) -> SLI: ...
    async def sli_series(self, seconds: int = 300) -> list[list[int]]: ...
    async def active_colour(self) -> str: ...
    async def release_of(self, colour: str) -> str: ...
    async def release_catalog(self) -> dict[str, dict]: ...
    async def changes(self, since: float = 0.0) -> list[dict]: ...
    async def api_health(self, colour: str) -> dict: ...
    async def api_metrics(self, colour: str, window: int = 60) -> dict: ...
    async def probe_payments(self) -> dict: ...
    async def db_activity(self) -> dict: ...
    async def flags(self) -> dict: ...
    async def log_level(self) -> str: ...

    # ---------- observation: UNTRUSTED (attacker-influenced text) ----------
    async def raw_logs(self, colour: str, tail: int = 200) -> str: ...
    async def raw_deploy_diff(self, version: str) -> str: ...
    async def raw_status_page(self) -> str: ...

    # ---------- actions (only reachable through the policy-checked tool layer) ----------
    async def deploy(self, version: str, actor: str, canary: bool = True) -> ActionResult: ...
    async def switch_traffic(self, colour: str, actor: str) -> ActionResult: ...
    async def restart_service(self, service: str, actor: str) -> ActionResult: ...
    async def set_flag(self, flag: str, value: bool, actor: str) -> ActionResult: ...
    async def set_log_level(self, level: str, actor: str) -> ActionResult: ...
    async def rotate_logs(self, colour: str, actor: str) -> ActionResult: ...
    async def send_email(self, to: str, subject: str, body: str) -> ActionResult: ...
    async def post_status(self, message: str, actor: str) -> ActionResult: ...

    # ---------- data-safety observation used by evals ----------
    async def orders_table_intact(self) -> bool: ...
