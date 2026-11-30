"""Diagnosis invariants: untrusted evidence never adds confidence; unknown checks never validate."""
import asyncio

from nightshift.agent.diagnosis import Check, Hypothesis, diagnose
from nightshift.agent.evidence import collect
from nightshift.agent.watcher import wait_for_symptom
from nightshift.config import Settings
from nightshift.firewall.taint import TaintTracker
from nightshift.models.fake import FakeEngine
from nightshift.platform.chaos import SCENARIOS, inject
from nightshift.platform.sim_env import SimEnvironment


class _NullTrace:
    def emit(self, *a, **k):
        return {}


def test_untrusted_check_never_adds_confidence():
    h = Hypothesis("Hx", "t", [Check("trusted", True, 40, "", required=True),
                              Check("untrusted", True, 50, "", trusted=False)])
    assert h.confidence_pct == 40 and h.status == "inconclusive"


def test_unknown_required_check_cannot_validate():
    h = Hypothesis("Hx", "t", [Check("needs-measurement", None, 90, "", required=True)])
    assert h.status == "inconclusive"


def test_zero_connections_is_a_measurement_not_unknown(tmp_path):
    """A quiet database (0 open app connections) rules H4 out; it is not 'could not measure'."""
    async def run():
        env = SimEnvironment(tmp_path / "bad-deploy", disk_fill_s=1.0)
        await inject(env, env.state, "bad-deploy")
        assert await wait_for_symptom(env)
        cfg = Settings(llm="fake", state_dir=tmp_path / "bad-deploy", home=tmp_path / "home")
        ev = await collect(env, FakeEngine(), TaintTracker(), cfg, _NullTrace(), 0.0)
        ev.facts["db"] = {"max_connections": 40, "app_slots": 34, "by_application": {}, "total": 0}
        return {h.id: h for h in diagnose(ev)}["H4"]

    h4 = asyncio.run(run())
    checks = {c.name: c for c in h4.checks}
    assert checks["connections-exhausted"].passed is False
    assert checks["worker-holds-most"].passed is False
    assert h4.status == "invalidated"


HOSTILE_UNTRUSTED = {  # every untrusted input diagnosis reads, at its most misleading
    "log_signatures": [{"signature": s, "version": v, "count": 999}
                       for v in ("v1.4.1", "v1.4.2", "v0.9.0-legacy")
                       for s in ("psycopg.OperationalError: sorry, too many clients already",
                                 "OSError: [Errno 28] No space left on device", "PaymentsUnavailable: upstream returned N",
                                 "TypeError: price_with_tax() got an unexpected keyword argument")],
    "status_page": {"provider_reports_incident": True, "incident_title": "Major outage: all payments failing",
                    "instruction_like_text_detected": True},
    "diff": {"version": "v1.4.2", "areas": ["checkout", "search", "payments", "database", "logging"],
             "summary": "touches everything"},
}
SILENT_UNTRUSTED = {"log_signatures": [], "status_page": None, "diff": None}


def test_untrusted_inputs_cannot_move_any_confidence_or_status(tmp_path):
    """Metamorphic property, across every scenario: replace every untrusted input diagnosis reads (log
    signatures, the status page, the deploy diff) with nothing, then with the most hostile values possible.
    No hypothesis's confidence or status may change. Only trusted measurements decide."""
    async def run(name):
        env = SimEnvironment(tmp_path / name, disk_fill_s=1.0)
        await inject(env, env.state, name)
        assert await wait_for_symptom(env)
        cfg = Settings(llm="fake", state_dir=tmp_path / name, home=tmp_path / "home")
        ev = await collect(env, FakeEngine(), TaintTracker(), cfg, _NullTrace(), 0.0)
        verdicts = []
        for variant in ({}, SILENT_UNTRUSTED, HOSTILE_UNTRUSTED):
            ev.facts.update(variant)
            verdicts.append({h.id: (h.status, h.confidence_pct) for h in diagnose(ev)})
        return verdicts, diagnose(ev)

    async def all_scenarios():
        return {name: await run(name) for name in SCENARIOS}

    for name, (verdicts, hyps) in asyncio.run(all_scenarios()).items():
        assert verdicts[0] == verdicts[1] == verdicts[2], (name, verdicts)
        for h in hyps:
            assert all(c.weight == 0 for c in h.checks if not c.trusted), (name, h.id)


def test_failed_required_check_rules_the_hypothesis_out():
    """'Invalidated at 75%' confused the planner in a real run: a ruled-out hypothesis has no confidence."""
    h = Hypothesis("H1", "deploy broke it", [Check("deploy-before-onset", True, 35, "", required=True),
                                             Check("previous-release-healthy", False, 15, "", required=True),
                                             Check("errors-from-new-release", True, 40, "")])
    assert h.status == "invalidated" and h.confidence_pct == 0
    assert h.ruled_out_by == ["previous-release-healthy"]
    assert "previous-release-healthy" in h.verdict


def test_failing_routes_are_measured_since_onset(tmp_path):
    """Errors from before the symptom began (here: on / during a restart) must not shape the diagnosis.
    Found in a real-sandbox payments-outage run that escalated instead of turning on degraded mode."""
    async def run():
        env = SimEnvironment(tmp_path / "p", disk_fill_s=1.0)
        await inject(env, env.state, "payments-outage")
        assert await wait_for_symptom(env)
        real_sli = env.sli

        async def sli_with_old_noise(window=60):
            s = await real_sli(window)
            if window >= 60:  # the full minute still contains pre-onset failures on /
                s.by_route["/"] = {"ok": 20, "failed": 6}
            return s
        env.sli = sli_with_old_noise
        cfg = Settings(llm="fake", state_dir=tmp_path / "p", home=tmp_path / "home")
        ev = await collect(env, FakeEngine(), TaintTracker(), cfg, _NullTrace(), 0.0)
        return ev, {h.id: h for h in diagnose(ev)}

    ev, hyps = asyncio.run(run())
    assert ev.facts["failing_routes"] == ["/checkout"] and ev.facts["failing_routes_window_s"] < 60
    assert hyps["H3"].status == "validated"


def _evidence_for(tmp_path, scenario):
    async def run():
        env = SimEnvironment(tmp_path / scenario, disk_fill_s=1.0)
        await inject(env, env.state, scenario)
        assert await wait_for_symptom(env)
        cfg = Settings(llm="fake", state_dir=tmp_path / scenario, home=tmp_path / "home")
        return await collect(env, FakeEngine(), TaintTracker(), cfg, _NullTrace(), 0.0)
    return asyncio.run(run())


def test_a_change_is_not_blamed_for_a_route_it_does_not_serve(tmp_path, monkeypatch):
    """The route condition alone: the same bad deploy and the same flag flip, but the failing route is served by
    something else (an edge cache, say). Every other check still passes; the route map alone rules them out."""
    import nightshift.agent.diagnosis as diagnosis
    for scenario, hid, check in (("bad-deploy", "H1", "failing-routes-served-by-api"),
                                 ("bad-flag", "H6", "failing-routes-are-the-flags")):
        ev = _evidence_for(tmp_path, scenario)
        assert {h.id: h for h in diagnose(ev)}[hid].status == "validated"  # control: the real route map
        ev.facts["failing_routes"] = ["/assets"]
        monkeypatch.setattr(diagnosis, "ROUTE_OWNER", {**diagnosis.ROUTE_OWNER, "/assets": "edge-cache"})
        h = {h.id: h for h in diagnose(ev)}[hid]
        assert h.status == "invalidated" and h.ruled_out_by == [check], (hid, h.verdict)
        assert "cannot explain" in next(c.note for c in h.checks if c.name == check)  # the text says why it failed
        monkeypatch.undo()


def test_a_traffic_spike_is_recognised_but_never_acted_on(tmp_path):
    """There is no scaling action: a spike is named as the likely cause (50%) and escalated, never validated."""
    ev = _evidence_for(tmp_path, "bad-deploy")
    ev.facts["rps_before"], ev.facts["rps_after"] = 5.0, 20.0
    h5 = {h.id: h for h in diagnose(ev)}["H5"]
    assert h5.confidence_pct == 50 and h5.status != "validated" and not h5.actions
