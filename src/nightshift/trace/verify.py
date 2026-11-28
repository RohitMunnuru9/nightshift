"""`nightshift verify-trace`: prove a trace has not been edited, reordered, or truncated."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from .keys import public_from_b64
from .writer import GENESIS, event_hash


@dataclass
class VerifyReport:
    ok: bool
    events: int
    checkpoints: int
    problems: list[str] = field(default_factory=list)
    run: dict = field(default_factory=dict)


def verify_trace(path: Path) -> VerifyReport:
    lines = [ln for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    problems: list[str] = []
    if not lines:
        return VerifyReport(False, 0, 0, ["empty trace"])
    events = []
    for i, line in enumerate(lines):
        try:
            events.append(json.loads(line))
        except ValueError:
            problems.append(f"line {i + 1}: not valid JSON")
            return VerifyReport(False, i, 0, problems)

    head = events[0]
    if head.get("type") != "trace_start":
        problems.append("first event is not trace_start")
    try:
        pub = public_from_b64(head["data"]["public_key"])
    except Exception:
        return VerifyReport(False, len(events), 0, problems + ["trace_start has no usable public key"])

    prev = GENESIS
    checkpoints = 0
    last_signed_count = -1
    for i, ev in enumerate(events):
        if ev.get("seq") != i:
            problems.append(f"event {i}: seq is {ev.get('seq')} (reordered or missing events)")
        if ev.get("prev") != prev:
            problems.append(f"event {i}: chain broken (prev hash does not match)")
        if event_hash(ev) != ev.get("hash"):
            problems.append(f"event {i} ({ev.get('type')}): content was modified (hash mismatch)")
        if ev.get("type") == "checkpoint":
            d = ev["data"]
            try:
                pub.verify(base64.b64decode(d["signature"]), f"{d['signed_head']}:{d['signed_count']}".encode())
                checkpoints += 1
                last_signed_count = d["signed_count"]
            except (InvalidSignature, KeyError, ValueError):
                problems.append(f"event {i}: checkpoint signature is invalid")
            if d.get("signed_head") != prev or d.get("signed_count") != i:
                problems.append(f"event {i}: checkpoint does not cover the events before it")
        prev = ev.get("hash")

    if events[-1].get("type") != "checkpoint":
        problems.append("trace does not end with a signed checkpoint (truncated, or the run is still live)")
    elif last_signed_count != len(events) - 1:
        problems.append("final checkpoint does not cover the whole trace")
    return VerifyReport(not problems, len(events), checkpoints, problems, head.get("data", {}))
