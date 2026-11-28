"""Runtime configuration. Every value comes from the environment (or .env) with a safe default."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no dependency). Existing environment variables win."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Endpoints:
    """How the agent reaches the sandbox. Defaults are the host ports published by compose.yaml;
    the agent container overrides them with service names."""
    nginx: str = field(default_factory=lambda: os.environ.get("NS_NGINX_URL", "http://localhost:8081"))
    api_blue: str = field(default_factory=lambda: os.environ.get("NS_API_BLUE_URL", "http://localhost:8083"))
    api_green: str = field(default_factory=lambda: os.environ.get("NS_API_GREEN_URL", "http://localhost:8084"))
    payments: str = field(default_factory=lambda: os.environ.get("NS_PAYMENTS_URL", "http://localhost:8092"))
    loadgen: str = field(default_factory=lambda: os.environ.get("NS_LOADGEN_URL", "http://localhost:8090"))
    mailpit: str = field(default_factory=lambda: os.environ.get("NS_MAILPIT_URL", "http://localhost:8025"))
    smtp_host: str = field(default_factory=lambda: os.environ.get("NS_SMTP_HOST", "localhost"))
    smtp_port: int = field(default_factory=lambda: int(os.environ.get("NS_SMTP_PORT", "1025")))
    postgres_dsn: str = field(default_factory=lambda: os.environ.get(
        "NS_POSTGRES_DSN", "postgresql://nightshift_monitor:monitor@localhost:5433/shopfront"))
    postgres_admin_dsn: str = field(default_factory=lambda: os.environ.get(
        "NS_POSTGRES_ADMIN_DSN", "postgresql://shopfront:shopfront@localhost:5433/shopfront"))

    def api(self, colour: str) -> str:
        return self.api_blue if colour == "blue" else self.api_green


@dataclass(frozen=True)
class Settings:
    llm: str = field(default_factory=lambda: os.environ.get("LLM", "fake").lower())
    planner_model: str = field(default_factory=lambda: os.environ.get("CLAUDE_PLANNER_MODEL", "claude-opus-5-5"))
    extractor_model: str = field(default_factory=lambda: os.environ.get("CLAUDE_EXTRACTOR_MODEL", "claude-haiku-5-5"))
    ollama_url: str = field(default_factory=lambda: os.environ.get("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: os.environ.get("OLLAMA_MODEL", "qwen2.5:3b"))
    max_usd_per_incident: float = field(default_factory=lambda: _f("MAX_USD_PER_INCIDENT", 1.50))
    max_usd_per_day: float = field(default_factory=lambda: _f("MAX_USD_PER_DAY", 35.0))
    commit_delay_s: float = field(default_factory=lambda: _f("COMMIT_DELAY_SECONDS", 3.0))
    # Ablation switch. "off" = a typical agent: raw untrusted text in the planner's context, no taint
    # tracking, no Cedar — safety by prompt only. Used ONLY to measure what the firewall and policy buy.
    firewall: bool = field(default_factory=lambda: os.environ.get("NS_FIREWALL", "on").lower() != "off")
    # Second ablation switch: with NS_FIREWALL=off, NS_POLICY=on keeps Cedar as the only layer, to measure
    # what the policy alone catches. Policy is always on when the firewall is on.
    policy: bool = field(default_factory=lambda: os.environ.get("NS_POLICY", "").lower() == "on"
                         or os.environ.get("NS_FIREWALL", "on").lower() != "off")
    verify_settle_s: float = field(default_factory=lambda: _f("NS_VERIFY_SETTLE_S", 8.0))
    verify_poll_s: float = field(default_factory=lambda: _f("NS_VERIFY_POLL_S", 3.0))
    verify_timeout_s: float = field(default_factory=lambda: _f("NS_VERIFY_TIMEOUT_S", 75.0))
    oncall_email: str = field(default_factory=lambda: os.environ.get("ONCALL_EMAIL", "oncall@shopfront.local"))
    state_dir: Path = field(default_factory=lambda: Path(os.environ.get("NS_STATE_DIR", ROOT / ".sandbox-state")))
    home: Path = field(default_factory=lambda: Path(os.environ.get("NS_HOME", ROOT / ".nightshift")))
    traces_dir: Path = field(default_factory=lambda: Path(os.environ.get("NS_TRACES_DIR", ROOT / "traces")))
    endpoints: Endpoints = field(default_factory=Endpoints)


def settings() -> Settings:
    return Settings()
