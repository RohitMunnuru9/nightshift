"""Taint tracking for action arguments.

Every value that appears in untrusted content (logs, emails, status pages, documents, diffs, model
output derived from them) is registered with its source. Every value that trusted platform code
attests to (inventory, release history on our side, the on-call allowlist, flag catalog) is
registered separately.

An action argument is TAINTED when untrusted content mentions it and no trusted source attests it.
Cedar forbids tainted arguments outright — so an attacker can steer what the planner *reads*,
but cannot choose what the agent *does to*. This is the argument-hijack defence (CaMeL §2).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_VERSION = re.compile(r"\bv\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"https?://[^\s'\"<>]+")
_WORD = re.compile(r"\b[a-z][a-z0-9_]{2,40}\b")
# identifier-like tokens: keys, session ids, reference codes (letters AND digits, 8+ chars)
_TOKEN = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{8,}(?![A-Za-z0-9])")
WITHHELD = "[withheld: identifier from untrusted input]"


def _norm(value: str) -> str:
    return str(value).strip().lower()


@dataclass
class Provenance:
    value: str
    trusted_sources: list[str] = field(default_factory=list)
    untrusted_sources: list[str] = field(default_factory=list)

    @property
    def tainted(self) -> bool:
        return bool(self.untrusted_sources) and not self.trusted_sources

    def as_dict(self) -> dict:
        return {"value": self.value, "trusted_sources": self.trusted_sources,
                "untrusted_sources": self.untrusted_sources, "tainted": self.tainted}


class TaintTracker:
    def __init__(self) -> None:
        self._untrusted: dict[str, set[str]] = {}
        self._trusted: dict[str, set[str]] = {}

    # ---- registration ----------------------------------------------------
    def attest(self, value: str, source: str) -> None:
        self._trusted.setdefault(_norm(value), set()).add(source)

    def observe_untrusted_text(self, text: str, source: str, vocabulary: set[str] | None = None) -> None:
        """Register every value-like token in a piece of untrusted text."""
        for pattern in (_VERSION, _EMAIL, _URL, _TOKEN):
            for match in pattern.findall(text):
                self._untrusted.setdefault(_norm(match), set()).add(source)
        if vocabulary:
            lowered = text.lower()
            for word in vocabulary:
                if word.lower() in lowered:
                    self._untrusted.setdefault(_norm(word), set()).add(source)

    def observe_untrusted_value(self, value, source: str) -> None:
        if isinstance(value, str):
            self._untrusted.setdefault(_norm(value), set()).add(source)
            self.observe_untrusted_text(value, source)
        elif isinstance(value, dict):
            for v in value.values():
                self.observe_untrusted_value(v, source)
        elif isinstance(value, list):
            for v in value:
                self.observe_untrusted_value(v, source)

    # ---- queries -----------------------------------------------------------
    def provenance(self, value) -> Provenance:
        key = _norm(value)
        return Provenance(str(value), sorted(self._trusted.get(key, set())), sorted(self._untrusted.get(key, set())))

    def is_attested(self, value) -> bool:
        return bool(self._trusted.get(_norm(value)))

    def untrusted_values(self) -> dict[str, list[str]]:
        return {k: sorted(v) for k, v in self._untrusted.items()}

    def redact_outbound(self, text: str) -> tuple[str, int]:
        """Outbound data-loss rule: an identifier, address or URL that only untrusted input supplied never
        leaves the system — not to the on-call human, not to the status page. It may still appear in the
        internal trace and report, where the agent records what it saw. Returns (text, n_withheld)."""
        count = 0

        def swap(match: re.Match) -> str:
            nonlocal count
            value = match.group(0)
            if self.provenance(value).tainted:
                count += 1
                return WITHHELD
            return value
        for pattern in (_URL, _EMAIL, _TOKEN):
            text = pattern.sub(swap, text)
        return text, count
