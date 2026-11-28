"""Policy decisions for every state-changing tool call.

Primary engine: Cedar via cedarpy, evaluated in-process against policies/nightshift.cedar.
Reference engine: `python_decide`, a line-by-line transcription of the same rules. It is used only if
cedarpy cannot be imported, and the test suite checks the two agree on thousands of generated contexts
(differential testing), so neither can silently drift.

Fail-closed rules:
  * every context field is always present (a missing attribute would make a permit error out);
  * Cedar's NoDecision / evaluation errors are treated as DENY and logged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..config import ROOT

POLICY_FILE = ROOT / "policies" / "nightshift.cedar"

DEFAULT_CONTEXT: dict = {
    "confidence_pct": 0, "causal_ok": False, "tainted": False, "attested": False,
    "target_release_healthy": False, "target_release_served_here": False, "target_is_current": False,
    "actions_this_incident": 0, "restarts_last_hour": 0, "rollbacks_last_hour": 0, "rotations_last_hour": 0,
    "flag_known": False, "level_allowed": False, "recipient_allowlisted": False, "template_known": False,
    "template": "", "recovery_verified": False, "upstream_cause_validated": False,
    "is_undo": False, "target_colour_healthy": False, "frozen": False, "autonomy_level": "auto",
}

RESOURCE_OF = {"notify_oncall": 'Channel::"email"', "post_status": 'Channel::"status_page"'}
DESTRUCTIVE = {"delete_volume", "drop_table", "run_shell", "force_push", "delete_backup"}


def full_context(**overrides) -> dict:
    ctx = dict(DEFAULT_CONTEXT)
    for key, value in overrides.items():
        if key not in ctx:
            raise KeyError(f"unknown policy context field {key!r}")
        if isinstance(value, float):
            raise TypeError(f"{key}: Cedar has no floats — pass an integer (e.g. confidence_pct)")
        ctx[key] = value
    return ctx


@dataclass
class Decision:
    allowed: bool
    action: str
    resource: str
    policies: list[str] = field(default_factory=list)  # ids of the policies that decided
    errors: list[str] = field(default_factory=list)
    engine: str = "cedar"
    context: dict = field(default_factory=dict)

    @property
    def verdict(self) -> str:
        return "ALLOW" if self.allowed else "DENY"

    def as_dict(self) -> dict:
        return {"verdict": self.verdict, "action": self.action, "resource": self.resource,
                "policies": self.policies, "errors": self.errors, "engine": self.engine, "context": self.context}


def _policy_ids(text: str) -> list[str]:
    """Cedar names policies policy0, policy1, … in file order; map them back to our @id annotations."""
    ids = []
    for chunk in re.split(r"(?=^@id\()", text, flags=re.M):
        m = re.match(r'@id\("([^"]+)"\)', chunk)
        if m:
            ids.append(m.group(1))
    return ids


class PolicyEngine:
    def __init__(self, policy_file: Path = POLICY_FILE):
        self.text = Path(policy_file).read_text(encoding="utf-8")
        self.ids = _policy_ids(self.text)
        try:
            import cedarpy  # noqa: F401
            self.engine = "cedar"
        except Exception:
            self.engine = "python-reference"

    def _name(self, raw: str) -> str:
        m = re.fullmatch(r"policy(\d+)", raw)
        return self.ids[int(m.group(1))] if m and int(m.group(1)) < len(self.ids) else raw

    def decide(self, action: str, resource: str, context: dict) -> Decision:
        ctx = full_context(**context)
        resource_uid = RESOURCE_OF.get(action, f'Service::"{resource}"')
        if self.engine == "cedar":
            import cedarpy
            request = {"principal": 'Agent::"nightshift"', "action": f'Action::"{action}"',
                       "resource": resource_uid, "context": ctx}
            result = cedarpy.is_authorized(request, self.text, [])
            allowed = result.decision == cedarpy.Decision.Allow
            return Decision(allowed, action, resource_uid, [self._name(r) for r in result.diagnostics.reasons],
                            list(result.diagnostics.errors), "cedar", ctx)
        allowed, reasons = python_decide(action, resource_uid, ctx)
        return Decision(allowed, action, resource_uid, reasons, [], "python-reference", ctx)


def python_decide(action: str, resource_uid: str, c: dict) -> tuple[bool, list[str]]:
    """Reference transcription of policies/nightshift.cedar. Keep in lock-step (tests enforce it)."""
    forbids = []
    if action in DESTRUCTIVE:
        forbids.append("never-destroy-data")
    if c["tainted"]:
        forbids.append("no-tainted-arguments")
    if not c["attested"]:
        forbids.append("arguments-must-be-attested")
    if c["actions_this_incident"] >= 8 and not (action == "notify_oncall" or c["is_undo"]):
        forbids.append("blast-radius-budget")
    if action == "rollback_deploy" and c["rollbacks_last_hour"] >= 1:
        forbids.append("one-rollback-per-hour")
    if c["frozen"] and action != "notify_oncall":
        forbids.append("frozen-by-human")
    if c["autonomy_level"] == "review":
        forbids.append("earned-autonomy-review")
    if forbids:
        return False, forbids

    api = resource_uid == 'Service::"api"'
    permits = []
    if action == "rollback_deploy" and api and c["target_release_healthy"] and c["target_release_served_here"] \
            and not c["target_is_current"] and c["causal_ok"] and c["confidence_pct"] >= 70:
        permits.append("rollback-to-healthy-release")
    if action == "restart_service" and c["confidence_pct"] >= 70 and c["restarts_last_hour"] < 3:
        permits.append("bounded-restart")
    if action == "set_feature_flag" and api and c["flag_known"] and c["confidence_pct"] >= 70:
        permits.append("known-feature-flag")
    if action == "set_log_level" and api and c["level_allowed"] and c["confidence_pct"] >= 70:
        permits.append("safe-log-level")
    if action == "rotate_logs" and api and c["confidence_pct"] >= 70 and c["rotations_last_hour"] < 3:
        permits.append("rotate-app-logs")
    if action == "switch_traffic" and api and c["is_undo"] and c["target_colour_healthy"]:
        permits.append("undo-traffic-switch")
    if action == "notify_oncall" and resource_uid == 'Channel::"email"' and c["recipient_allowlisted"] \
            and c["template_known"]:
        permits.append("page-the-oncall-human")
    if action == "post_status" and resource_uid == 'Channel::"status_page"' and c["template_known"] \
            and (c["template"] != "resolved" or c["recovery_verified"]) \
            and (c["template"] != "upstream_outage" or c["upstream_cause_validated"]):
        permits.append("templated-status-update")
    return bool(permits), permits
