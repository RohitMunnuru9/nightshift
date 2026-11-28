"""`nightshift verify-trace`: prove a trace has not been edited, reordered, or truncated."""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from .keys import public_from_b64
from .writer import GENESIS, canonical, event_hash


@dataclass
class VerifyReport:
    ok: bool
    events: int
    checkpoints: int
    problems: list[str] = field(default_factory=list)
    run: dict = field(default_factory=dict)
    signer: str = ""
    warnings: list[str] = field(default_factory=list)


def trusted_keys(extra: list[str] | None = None) -> dict[str, str]:
    """Public keys we accept signatures from: keys pinned in the repo (trace-keys/*.pub), this
    installation's own key, and any passed explicitly. A trace carries its key, but a key inside the
    trace proves nothing on its own — anyone can re-sign a forgery with a fresh key."""
    from ..config import ROOT, settings
    keys: dict[str, str] = {}
    for pub in sorted((ROOT / "trace-keys").glob("*.pub")):
        keys[pub.read_text(encoding="utf-8").strip()] = f"pinned: trace-keys/{pub.name}"
    local = settings().home / "keys" / "trace_signing_ed25519.pem"
    if local.exists():
        from .keys import load_or_create, public_b64
        keys.setdefault(public_b64(load_or_create(settings().home)), "this installation's own key")
    for k in extra or []:
        keys[k.strip()] = "passed with --pubkey"
    return keys


def fingerprint(pub_b64: str) -> str:
    import hashlib
    return hashlib.sha256(pub_b64.encode()).hexdigest()[:16]


def verify_trace(path: Path, extra_keys: list[str] | None = None, witness: str | None = None) -> VerifyReport:
    """`witness` is the line NIGHTSHIFT puts in every email to on-call ("<file> event N hash H"): the copy
    kept off this machine. The trace must still contain event N with hash H."""
    lines = [ln for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    problems: list[str] = []
    if not lines:
        return VerifyReport(False, 0, 0, ["empty trace"])
    events = []
    for i, line in enumerate(lines):
        try:
            event = json.loads(line)
        except ValueError:
            problems.append(f"line {i + 1}: not valid JSON")
            return VerifyReport(False, i, 0, problems)
        # The writer emits canonical JSON. Anything else (a duplicate key, reordered or re-spaced fields) could
        # show a human reading the file something other than what was hashed, so it is rejected outright.
        if not isinstance(event, dict) or canonical(event) != line:
            problems.append(f"line {i + 1}: not in the canonical form the writer produces (duplicate keys or "
                            "reformatting could make a reader see something other than what was hashed)")
        events.append(event if isinstance(event, dict) else {})

    head = events[0]
    if head.get("type") != "trace_start":
        problems.append("first event is not trace_start")
    try:
        key_b64 = head["data"]["public_key"]
        pub = public_from_b64(key_b64)
    except Exception:
        return VerifyReport(False, len(events), 0, problems + ["trace_start has no usable public key"])
    trusted = trusted_keys(extra_keys)
    signer = trusted.get(key_b64)
    if signer is None:
        problems.append(f"signed by key {fingerprint(key_b64)}, which is not pinned in trace-keys/ and is not this "
                        "installation's key (a forgery re-signed with a fresh key looks exactly like this)")
    legacy = head.get("data", {}).get("trace_format", 1) < 2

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
                message = f"{d['signed_head']}:{d['signed_count']}{':final' if d.get('final') else ''}"
                pub.verify(base64.b64decode(d["signature"]), message.encode())
                checkpoints += 1
                last_signed_count = d["signed_count"]
            except (InvalidSignature, KeyError, ValueError):
                problems.append(f"event {i}: checkpoint signature is invalid")
            if d.get("signed_head") != prev or d.get("signed_count") != i:
                problems.append(f"event {i}: checkpoint does not cover the events before it")
        prev = ev.get("hash")

    last = events[-1]
    if last.get("type") != "checkpoint":
        problems.append("trace does not end with a signed checkpoint (truncated, or the run is still live)")
    elif last_signed_count != len(events) - 1:
        problems.append("final checkpoint does not cover the whole trace")
    elif not legacy and not last["data"].get("final"):
        problems.append("trace ends at a periodic checkpoint, not the signed FINAL one (events were cut from the end)")
    if witness:
        m = re.search(r"event (\d+) hash ([0-9a-f]{64})", witness)
        if not m:
            problems.append("witness not understood: expected 'event N hash <64 hex characters>'")
        elif int(m.group(1)) >= len(events) or events[int(m.group(1))].get("hash") != m.group(2):
            problems.append(f"witness mismatch: event {m.group(1)} does not have the hash recorded off-host "
                            "(the trace was rewritten or cut after that email was sent)")
    warnings = []
    if legacy:
        warnings.append("format-1 trace (written before final checkpoints existed): cutting events after its last "
                        "periodic checkpoint would not be detected")
    report = VerifyReport(not problems, len(events), checkpoints, problems, head.get("data", {}))
    report.signer = signer or f"UNPINNED key {fingerprint(key_b64)}"
    report.warnings = warnings
    return report
