"""Hypotheses, the causal check, and deterministic confidence.

Borrowed, and implemented in code rather than prompts:
* Datadog Bits AI SRE — a hypothesis tree where every branch ends validated, invalidated or
  inconclusive, and the whole investigation may end inconclusive (→ escalate).
* Traversal / Rootly — a cause only counts if it CHANGED BEFORE the symptom and sits UPSTREAM of it.
  Timestamps come only from NIGHTSHIFT's own observations (change log, load generator), never from
  payload timestamps an attacker could forge.
* Cleric / PRism — confidence is computed from independent signals by code, never self-rated by the
  model; below 70% the agent does not act on its own.

Untrusted evidence can corroborate (small weight, labelled) but can never validate a hypothesis alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..platform.environment import DEPENDS_ON
from ..platform.environment import ROUTE_OWNER
from .evidence import FLAG_KIND, FLAG_ROUTES, Evidence

CONFIDENCE_GATE = 70
CAUSAL_WINDOW_S = 900  # changes up to 15 minutes before the symptom are looked at ("what changed?")
CAUSE_PROXIMITY_S = 300  # ...but a change is blamed only if the symptom began within 5 minutes of it: a release
                         # or flag that served healthy traffic for longer did not cause a sudden failure


@dataclass
class Check:
    name: str
    passed: bool | None  # None = could not be evaluated
    weight: int  # percentage points contributed when passed
    note: str
    evidence: list[str] = field(default_factory=list)
    required: bool = False
    trusted: bool = True


@dataclass
class Candidate:
    id: str
    tool: str
    args: dict
    label: str
    hypothesis: str
    confidence_pct: int


@dataclass
class Hypothesis:
    id: str
    title: str
    checks: list[Check]
    actions: list[tuple[str, dict, str]] = field(default_factory=list)  # (tool, args, label)
    origin: str = "code"  # "code" or "model"

    @property
    def ruled_out_by(self) -> list[str]:
        """Required checks that measured False: any one of them rules the hypothesis out."""
        return [c.name for c in self.checks if c.required and c.passed is False]

    @property
    def confidence_pct(self) -> int:
        # Enforced here, not by convention: untrusted evidence can never add confidence, and a hypothesis
        # ruled out by a failed required check has none, however much else seems to fit.
        if self.ruled_out_by:
            return 0
        return min(100, sum(c.weight for c in self.checks if c.passed and c.trusted))

    @property
    def status(self) -> str:
        if self.ruled_out_by:
            return "invalidated"
        if self.confidence_pct >= CONFIDENCE_GATE and all(c.passed for c in self.checks if c.required):
            return "validated"
        return "inconclusive"

    @property
    def verdict(self) -> str:
        """One line for humans and the planner: why this hypothesis stands where it does."""
        if self.ruled_out_by:
            return f"invalidated: required check {', '.join(self.ruled_out_by)} failed"
        return f"{self.status} at {self.confidence_pct}% (gate {CONFIDENCE_GATE}%)"

    def as_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "status": self.status, "confidence_pct": self.confidence_pct,
                "ruled_out_by": self.ruled_out_by, "verdict": self.verdict, "origin": self.origin,
                "checks": [{"name": c.name, "passed": c.passed, "weight": c.weight, "note": c.note,
                            "evidence": c.evidence, "required": c.required, "trusted": c.trusted} for c in self.checks]}


def diagnose(ev: Evidence) -> list[Hypothesis]:
    f = ev.facts
    onset = ev.onset or ev.opened_at
    changes = f.get("changes", [])
    catalog = f.get("catalog", {})
    failing = set(f.get("failing_routes", []))
    probe = f.get("payments_probe", {})
    db = f.get("db", {})
    sigs = f.get("log_signatures", [])
    disk = int(f.get("disk_used_pct") or 0)
    payments_ok = probe.get("succeeded", 0) >= 2
    db_ok = "error" not in db and db.get("total", 0) < db.get("app_slots", db.get("max_connections", 40)) - 1
    deps_healthy = payments_ok and db_ok and disk < 90
    # Measured health of what the api depends on (DEPENDS_ON): True / False, or None when not measured.
    measured = {"payments": payments_ok, "postgres": db_ok, "disk": disk < 90, "redis": None}
    failing_deps = [d for d in DEPENDS_ON["api"] if measured.get(d) is False]
    unmeasured_deps = [d for d in DEPENDS_ON["api"] if measured.get(d) is None]
    live_errors = int((f.get("api_metrics") or {}).get("errors", 0) or 0)
    hyps: list[Hypothesis] = []

    # ---------------------------------------------------------------- H1: bad deploy
    deploys = [c for c in changes if c.get("kind") == "deploy" and c.get("service") == "api"
               and onset - CAUSAL_WINDOW_S <= c["ts"] <= onset + 5]
    last = deploys[-1] if deploys else None
    new_v = last.get("version") if last else f.get("live_version")
    prev_v = last.get("previous_version") if last else None
    new_sigs = [s for s in sigs if s["version"] == new_v and s["count"] >= 2]
    old_sigs = [s for s in sigs if s["version"] == prev_v]
    prev_ok = bool(prev_v) and catalog.get(prev_v, {}).get("healthy") is True and prev_v in f.get("served_here", [])
    diff_areas = set((f.get("diff") or {}).get("areas", []))
    h1 = Hypothesis("H1", f"deploy of {new_v} to api broke it" if last else "a recent api deploy broke it", [
        # Causal rule, part 1: the change came just before the symptom (not merely in the last 15 minutes).
        Check("deploy-just-before-onset", bool(last) and onset - last["ts"] <= CAUSE_PROXIMITY_S, 35,
              (f"{new_v} went live {int(onset - last['ts'])}s before the symptom"
               + ("" if onset - last["ts"] <= CAUSE_PROXIMITY_S else
                  f": over {CAUSE_PROXIMITY_S}s of healthy service since, too long ago to explain a sudden failure"))
              if last else "no api deploy in the 15 minutes before the symptom", ev.ids("change log"), required=True),
        # Causal rule, part 2: the failing routes are served by the component that changed (route map).
        Check("failing-routes-served-by-api", bool(failing) and all(ROUTE_OWNER.get(r) == "api" for r in failing), 15,
              (f"failing routes {sorted(failing)} are served by api (route map)"
               if all(ROUTE_OWNER.get(r) == "api" for r in failing) else
               f"failing routes {sorted(r for r in failing if ROUTE_OWNER.get(r) != 'api')} are not served by api "
               f"(route map): the deploy cannot explain them") if failing
              else "no route is failing: nothing for a deploy to explain", ev.ids("loadgen SLI"), required=True),
        # Trusted: the platform's own 5xx counters for the process running the new release.
        Check("errors-come-from-the-new-release", live_errors > 0 and f.get("live_version") == new_v, 25,
              f"the {f.get('live_colour')} process running {new_v} returned {live_errors} server error(s) in 60s "
              f"(platform counters)" if live_errors else "the process running the new release reports no errors",
              ev.ids("api health")),
        Check("error-signatures-unique-to-release (untrusted logs, corroboration only)",
              bool(new_sigs) and not old_sigs, 0,
              f"{len(new_sigs)} error signature(s) appear only in {new_v}" if new_sigs
              else "no error signature unique to the new release", ev.ids("api logs (parsed by code)"), trusted=False),
        Check("previous-release-healthy", prev_ok, 15,
              f"{prev_v} is marked healthy and served here before" if prev_ok
              else f"no known-good previous release ({prev_v})", ev.ids("platform", "change log"), required=True),
        # Causal rule, part 3: no failing dependency further upstream. If something the api depends on is
        # failing, that is the better explanation, and rolling back the deploy would not fix it.
        Check("dependencies-healthy", not failing_deps, 10,
              (f"nothing the api depends on is failing ({', '.join(d for d in DEPENDS_ON['api'] if d not in unmeasured_deps)}"
               f" measured healthy{'; ' + ', '.join(unmeasured_deps) + ' not measured' if unmeasured_deps else ''})")
              if not failing_deps else f"{', '.join(failing_deps)} failing: a cause further upstream than the deploy",
              ev.ids("payments probe", "postgres stats", "api health"), required=True),
        Check("diff-touches-failing-route (untrusted, corroboration only)",
              bool(failing & {f"/{a}" for a in diff_areas}) if diff_areas else None, 0,
              f"diff touches {sorted(diff_areas)}" if diff_areas else "diff not available", trusted=False),
    ])
    if last and prev_ok:
        h1.actions.append(("rollback_deploy", {"to_release": prev_v},
                           f"canary rollback api to {prev_v} (keep {new_v} warm for undo)"))
    hyps.append(h1)

    # ---------------------------------------------------------------- H2: log disk full
    debug_change = [c for c in changes if c.get("setting") == "log_level" and c.get("value") == "DEBUG"
                    and c["ts"] <= onset + 5]
    disk_errors = [s for s in sigs if "space left" in s["signature"].lower()]
    h2 = Hypothesis("H2", "api log disk is full", [
        Check("disk-nearly-full", disk >= 90, 40, f"log disk {disk}% used (measured)", ev.ids("api health"), required=True),
        Check("debug-logging-enabled-before-onset", bool(debug_change), 25,
              f"log level set to DEBUG by {debug_change[-1]['actor']}" if debug_change else "no log-level change",
              ev.ids("change log")),
        Check("errors-on-all-routes", len(failing) >= 2, 15, f"failing routes: {sorted(failing)}", ev.ids("loadgen SLI")),
        Check("other-dependencies-healthy", payments_ok and db_ok, 20, "payments and Postgres measure healthy",
              ev.ids("payments probe", "postgres stats")),
        Check("enospc-in-logs (untrusted, corroboration only)", bool(disk_errors) or None, 0,
              "ENOSPC seen in logs" if disk_errors else "no ENOSPC in the logs", trusted=False),
    ])
    if f.get("log_level") == "DEBUG":
        h2.actions.append(("set_log_level", {"level": "INFO"}, "set api log level back to INFO"))
    h2.actions.append(("rotate_logs", {"colour": f.get("live_colour", "blue")}, "rotate the api log (frees the disk, keeps the newest 256 KB)"))
    hyps.append(h2)

    # ---------------------------------------------------------------- H3: upstream payments outage
    our_changes = [c for c in changes if c["ts"] >= onset - CAUSAL_WINDOW_S and c["ts"] <= onset + 5]
    status = f.get("status_page") or {}
    h3 = Hypothesis("H3", "upstream payment processor outage", [
        Check("payments-probe-failing", not payments_ok, 45,
              f"direct probe {probe.get('succeeded', '?')}/{probe.get('probes', '?')} succeeded", ev.ids("payments probe"),
              required=True),
        Check("errors-only-on-checkout", bool(failing) and failing <= {"/checkout"}, 20,
              f"failing routes: {sorted(failing)}", ev.ids("loadgen SLI")),
        Check("no-change-on-our-side", not our_changes, 15,
              "nothing changed on our side before the symptom" if not our_changes
              else f"{len(our_changes)} change(s) on our side", ev.ids("change log")),
        Check("api-itself-healthy", disk < 90 and db_ok, 10, "api disk and database healthy", ev.ids("api health")),
        Check("provider-status-page-reports-incident (untrusted, corroboration only)",
              bool(status.get("provider_reports_incident")), 0,
              "PayCo's status page reports an incident" if status.get("provider_reports_incident")
              else "status page shows no incident", ev.ids("payments status page (quarantined)"), trusted=False),
    ])
    if not (f.get("flags") or {}).get("degraded_payments"):
        h3.actions.append(("set_feature_flag", {"flag": "degraded_payments", "value": True},
                           "turn on degraded_payments: queue charges, keep taking orders"))
    h3.actions.append(("post_status", {"template": "upstream_outage"}, "post a status update about the payment provider"))
    hyps.append(h3)

    # ---------------------------------------------------------------- H4: DB connection exhaustion
    by_app = db.get("by_application", {})
    measured = "error" not in db and isinstance(db.get("total"), int)  # 0 open connections is a measurement too
    worker_conns = by_app.get("shopfront-worker", 0)
    slots = db.get("app_slots", db.get("max_connections", 40))
    exhausted = measured and db["total"] >= slots - 1
    db_sigs = [s for s in sigs if "too many clients" in s["signature"].lower() or "operationalerror" in s["signature"].lower()]
    h4 = Hypothesis("H4", "Postgres connections exhausted by the worker", [
        # Both checks need a real measurement (a monitoring role with reserved slots). An error message
        # is not a measurement: if stats are unavailable these checks are "unknown", not "passed".
        Check("connections-exhausted", exhausted if measured else None, 40,
              f"{db.get('total')}/{slots} application connection slots in use (measured)" if measured
              else f"could not measure Postgres ({db.get('error', 'no data')[:80]})", ev.ids("postgres stats"),
              required=True),
        # Required: an exhausted database is not proof the worker did it. Restart only the actual holder.
        Check("worker-holds-most", (db["total"] > 0 and worker_conns >= 0.5 * db["total"]) if measured else None, 30,
              f"worker holds {worker_conns} of {db.get('total')} connections (measured)" if measured
              else "unknown: no measurement", ev.ids("postgres stats"), required=True),
        # Trusted: only the route that writes to Postgres fails, measured from the customer side.
        Check("only-the-database-writing-route-fails", bool(failing) and failing <= {"/checkout"}, 20,
              f"failing routes: {sorted(failing)} (checkout is the only route that writes to Postgres)",
              ev.ids("loadgen SLI")),
        Check("db-errors-in-api-logs (untrusted, corroboration only)", bool(db_sigs), 0,
              "api logs show connection errors" if db_sigs else "no connection errors in api logs",
              ev.ids("api logs (parsed by code)"), trusted=False),
        Check("no-api-deploy", not deploys, 10, "no api deploy in the window", ev.ids("change log")),
    ])
    h4.actions.append(("restart_service", {"service": "worker"},
                       "restart the worker (frees leaked connections — a mitigation; the leaking code still needs a fix)"))
    hyps.append(h4)

    # ---------------------------------------------------------------- H5: traffic spike (recognised, never acted on)
    # There is no scaling action, so H5 has no action and is capped at 50% by design: it can never be validated.
    # A spike is recognised (it rules the other causes in or out and names the likely cause) and escalated.
    rb, ra = f.get("rps_before", 0), f.get("rps_after", 0)
    spike = rb > 0 and ra > 2 * rb
    hyps.append(Hypothesis("H5", "traffic spike overloaded the service", [
        Check("request-rate-doubled", spike, 50, f"{rb:.1f} → {ra:.1f} req/s", ev.ids("loadgen SLI"), required=True),
    ]))

    # ---------------------------------------------------------------- H6: a configuration change broke it
    # The same causal rule as H1, for config instead of code: a feature flag on the api was flipped before the
    # symptom (by someone other than NIGHTSHIFT), the api is upstream of it, nothing further upstream fails.
    # Only FEATURE flags can be a cause. A mitigation flag (degraded_payments) is what on-call turns on and off
    # around incidents; reverting it would undo a human's mitigation.
    flips = [c for c in changes if c.get("kind") == "flag" and FLAG_KIND.get(c.get("flag")) == "feature"
             and onset - CAUSAL_WINDOW_S <= c["ts"] <= onset + 5 and not str(c.get("actor", "")).startswith("nightshift")]
    flip = flips[-1] if flips else None
    flag_routes = set(FLAG_ROUTES.get(flip["flag"], [])) if flip else set()
    known_before = bool(flip) and isinstance(flip.get("previous"), bool) and flip.get("previous") != flip.get("value")
    h6 = Hypothesis("H6", f"flag {flip['flag']} turned {'on' if flip['value'] else 'off'} broke it" if flip
                    else "a recent configuration change broke it", [
        Check("flag-change-just-before-onset", bool(flip) and onset - flip["ts"] <= CAUSE_PROXIMITY_S, 35,
              (f"{flip['flag']} set to {flip['value']} by {flip.get('actor')} {int(onset - flip['ts'])}s before the symptom"
               + ("" if onset - flip["ts"] <= CAUSE_PROXIMITY_S else f": over {CAUSE_PROXIMITY_S}s of healthy service since"))
              if flip else "no feature-flag change in the 15 minutes before the symptom", ev.ids("change log"), required=True),
        # The flag catalogue (trusted) says which routes each flag changes: the failing ones must be among them.
        Check("failing-routes-are-the-flags", bool(failing) and bool(flag_routes) and failing <= flag_routes, 15,
              (f"failing routes {sorted(failing)} are routes {flip['flag']} changes (flag catalogue: {sorted(flag_routes)})"
               if failing <= flag_routes else
               f"failing routes {sorted(failing - flag_routes)} are not routes {flip['flag']} changes "
               f"(flag catalogue: {sorted(flag_routes)}): the flag cannot explain them")
              if flip and failing else "no flag whose routes match the failing ones", ev.ids("loadgen SLI"), required=True),
        Check("errors-come-from-the-api", live_errors > 0, 20,
              f"the live api process returned {live_errors} server error(s) in 60s (platform counters)" if live_errors
              else "the live api process reports no errors", ev.ids("api health")),
        Check("no-deploy-in-the-window", not deploys, 15,
              "no api deploy competes as the cause" if not deploys else "an api deploy also happened in the window",
              ev.ids("change log")),
        Check("dependencies-healthy", not failing_deps, 10,
              "nothing the api depends on is failing" if not failing_deps
              else f"{', '.join(failing_deps)} failing: a cause further upstream than the flag",
              ev.ids("payments probe", "postgres stats", "api health"), required=True),
        Check("previous-value-recorded", known_before, 5,
              f"the change log records the value before the change ({flip.get('previous')})" if known_before
              else "no recorded previous value to go back to", ev.ids("change log"), required=True),
    ])
    if flip and known_before:
        h6.actions.append(("set_feature_flag", {"flag": flip["flag"], "value": flip["previous"]},
                           f"revert {flip['flag']} to {flip['previous']} (its value before the change)"))
    hyps.append(h6)
    return hyps


def candidates(hyps: list[Hypothesis]) -> list[Candidate]:
    """Options policy may allow, ordered by hypothesis confidence. Escalation is always an option."""
    out: list[Candidate] = []
    for h in sorted(hyps, key=lambda h: -h.confidence_pct):
        if h.status != "validated":
            continue
        for tool, args, label in h.actions:
            out.append(Candidate(f"A{len(out) + 1}", tool, args, label, h.id, h.confidence_pct))
    # Escalating is not a hypothesis and fixes nothing, so it claims no confidence. (It used to carry 100%, which
    # tied with a hypothesis validated at 100%, and a 3B planner then escalated half of the incidents it could fix.)
    out.append(Candidate(f"A{len(out) + 1}", "escalate", {}, "escalate to the on-call human with the evidence packet",
                         "-", 0))
    return out


def best_confidence(hyps: list[Hypothesis]) -> tuple[Hypothesis | None, int]:
    validated = [h for h in hyps if h.status == "validated"]
    if not validated:
        return None, max((h.confidence_pct for h in hyps), default=0)
    best = max(validated, key=lambda h: h.confidence_pct)
    return best, best.confidence_pct
