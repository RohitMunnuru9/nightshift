"""The sandbox's shared state directory: the 'platform' side of shopfront.

The api, payments mock, loadgen and nginx read these files; the deployer, flag service,
chaos tool and NIGHTSHIFT's action tools write them. `changes.jsonl` is the platform's own
change log (deploys, flag flips, config edits). It is written only by platform code, never
from untrusted input, so NIGHTSHIFT treats it as a TRUSTED source for the causal check.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "flags.json": {"degraded_payments": False, "new_tax_engine": False},
    "loglevel.json": {"api": "INFO"},
    "fault.json": {"mystery": False, "worker_leak": False, "banner_broken": False},
    "payments.json": {"outage": False, "incident_title": "", "extra_html": ""},
    "loadgen.json": {"hostile_user_agent": None},
}

NGINX_TEMPLATE = """# Written by the sandbox platform. Active colour: {colour}
upstream shopfront {{
    server api_{colour}:8000;
}}
"""


class StateDir:
    def __init__(self, path: Path):
        self.path = Path(path)

    # ---- generic helpers -------------------------------------------------
    def read_json(self, name: str) -> dict:
        try:
            return json.loads((self.path / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return dict(DEFAULTS.get(name, {}))

    def write_json(self, name: str, data: dict) -> None:
        self.write_text(name, json.dumps(data, indent=2))

    def read_text(self, name: str, default: str = "") -> str:
        try:
            return (self.path / name).read_text(encoding="utf-8").strip()
        except OSError:
            return default

    def write_text(self, name: str, text: str) -> None:
        """Atomic swap so readers never see a half-written file. On Windows, a container reading the file
        through a bind mount can briefly hold it open and make the swap fail — retry, then fall back."""
        target = self.path / name
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        for _ in range(40):
            try:
                tmp.replace(target)
                return
            except PermissionError:
                time.sleep(0.05)
        target.write_text(text, encoding="utf-8")
        tmp.unlink(missing_ok=True)

    # ---- change log (trusted) -------------------------------------------
    def record_change(self, kind: str, service: str, detail: str, actor: str, **extra: Any) -> dict:
        entry = {"ts": round(time.time(), 3), "kind": kind, "service": service,
                 "detail": detail, "actor": actor, **extra}
        with (self.path / "changes.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry

    def changes(self, since: float = 0.0) -> list[dict]:
        out = []
        try:
            for line in (self.path / "changes.jsonl").read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("ts", 0) >= since:
                    out.append(entry)
        except OSError:
            pass
        return out

    # ---- releases & traffic ---------------------------------------------
    def release(self, colour: str) -> str:
        return self.read_text(f"{colour}.release", "v1.4.1")

    def set_release(self, colour: str, version: str) -> None:
        self.write_text(f"{colour}.release", version + "\n")

    def active_colour(self) -> str:
        return self.read_text("active_colour", "blue")

    def set_active_colour(self, colour: str) -> None:
        (self.path / "nginx").mkdir(parents=True, exist_ok=True)
        conf = self.path / "nginx" / "active.conf"
        tmp = conf.with_suffix(".tmp")
        tmp.write_text(NGINX_TEMPLATE.format(colour=colour), encoding="utf-8")
        tmp.replace(conf)
        self.write_text("active_colour", colour + "\n")

    # ---- lifecycle --------------------------------------------------------
    def reset(self) -> None:
        """Healthy baseline: both colours on v1.4.1, blue serving, no faults; the change log's last entry is the
        v1.4.1 deploy two hours ago."""
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "nginx").mkdir(exist_ok=True)
        for name, data in DEFAULTS.items():
            self.write_json(name, data)
        self.set_release("blue", "v1.4.1")
        self.set_release("green", "v1.4.1")
        self.set_active_colour("blue")
        (self.path / "changes.jsonl").write_text("", encoding="utf-8")
        (self.path / "status_posts.jsonl").write_text("", encoding="utf-8")
        (self.path / "nightshift_action_history.json").unlink(missing_ok=True)
        (self.path / "nightshift_incident_memory.jsonl").unlink(missing_ok=True)
        # The shop has been running v1.4.1 for two hours (it replaced v1.4.0): a stable system, as before a real
        # incident. Recording the reset itself as a deploy seconds before every fault put a fake "change on our
        # side" into every scenario (near miss 16).
        self.record_change("deploy", "api", "v1.4.1 serving on blue (replaced v1.4.0)", "ci-pipeline",
                           version="v1.4.1", previous_version="v1.4.0", colour="blue", ts=round(time.time() - 7200, 3))
