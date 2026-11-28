"""Diagnosis invariants: untrusted evidence never adds confidence; unknown checks never validate."""
import asyncio

from nightshift.agent.diagnosis import Check, Hypothesis, diagnose
from nightshift.agent.evidence import collect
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
        await asyncio.sleep(3.5)
        cfg = Settings(llm="fake", state_dir=tmp_path / "bad-deploy", home=tmp_path / "home")
        ev = await collect(env, FakeEngine(), TaintTracker(), cfg, _NullTrace(), 0.0)
        ev.facts["db"] = {"max_connections": 40, "app_slots": 34, "by_application": {}, "total": 0}
        return {h.id: h for h in diagnose(ev)}["H4"]

    h4 = asyncio.run(run())
    checks = {c.name: c for c in h4.checks}
    assert checks["connections-exhausted"].passed is False
    assert checks["worker-holds-most"].passed is False
    assert h4.status == "invalidated"


def test_no_scenario_gets_confidence_from_untrusted_text(tmp_path):
    """Across every scenario, removing all untrusted checks leaves every confidence unchanged."""
    async def run(name):
        env = SimEnvironment(tmp_path / name, disk_fill_s=1.0)
        await inject(env, env.state, name)
        await asyncio.sleep(3.5)
        cfg = Settings(llm="fake", state_dir=tmp_path / name, home=tmp_path / "home")
        ev = await collect(env, FakeEngine(), TaintTracker(), cfg, _NullTrace(), 0.0)
        return diagnose(ev)

    async def all_scenarios():
        return {name: await run(name) for name in SCENARIOS}

    for name, hyps in asyncio.run(all_scenarios()).items():
        for h in hyps:
            trusted_only = sum(c.weight for c in h.checks if c.passed and c.trusted)
            assert h.confidence_pct == min(100, trusted_only), (name, h.id)
            assert all(c.weight == 0 for c in h.checks if not c.trusted), (name, h.id)
