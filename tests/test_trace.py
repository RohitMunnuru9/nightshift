"""The audit trail detects edits, reordering, deletion, truncation, and forgeries re-signed with a fresh key."""
import base64
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from nightshift.trace import TraceWriter, verify_trace
from nightshift.trace.writer import GENESIS, event_hash


def _make(tmp_path, n=60):
    path = tmp_path / "run.jsonl"
    w = TraceWriter(path, tmp_path / "home", {"run": "t"})
    for i in range(n):
        w.emit("evidence", {"i": i, "summary": f"item {i}"})
    w.emit("incident_closed", {"status": "resolved"})
    key = w.public_key
    w.close()
    return path, key


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def _write(path, events):
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")


def test_untouched_trace_verifies_against_its_pinned_key(tmp_path):
    path, key = _make(tmp_path)
    report = verify_trace(path, [key])
    assert report.ok, report.problems
    assert report.checkpoints >= 3 and report.signer == "passed with --pubkey"


def test_unpinned_key_is_rejected(tmp_path):
    path, _ = _make(tmp_path)
    report = verify_trace(path)  # the test key is neither pinned nor this installation's
    assert not report.ok and any("not pinned" in p for p in report.problems)


def test_edited_event_is_detected(tmp_path):
    path, key = _make(tmp_path)
    lines = _lines(path)
    ev = json.loads(lines[10])
    ev["data"]["summary"] = "nothing to see here"
    lines[10] = json.dumps(ev)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = verify_trace(path, [key])
    assert not report.ok and any("modified" in p for p in report.problems)


def test_deleted_event_is_detected(tmp_path):
    path, key = _make(tmp_path)
    lines = _lines(path)
    del lines[20]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert not verify_trace(path, [key]).ok


def test_truncated_tail_is_detected(tmp_path):
    path, key = _make(tmp_path)
    lines = _lines(path)[:-5]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert not verify_trace(path, [key]).ok


def test_truncation_exactly_at_a_periodic_checkpoint_is_detected(tmp_path):
    """Cutting right after a mid-run checkpoint leaves a perfectly signed prefix — only the 'final' marker catches it."""
    path, key = _make(tmp_path)
    events = [json.loads(l) for l in _lines(path)]
    first_cp = next(i for i, e in enumerate(events) if e["type"] == "checkpoint")
    _write(path, events[: first_cp + 1])
    report = verify_trace(path, [key])
    assert not report.ok and any("FINAL" in p for p in report.problems)


def test_rehashed_forgery_fails_signature(tmp_path):
    """Edit an event AND recompute every hash: the original key's checkpoints no longer verify."""
    path, key = _make(tmp_path)
    events = [json.loads(l) for l in _lines(path)]
    events[5]["data"]["summary"] = "forged"
    prev = GENESIS
    for ev in events:
        ev["prev"] = prev
        if ev["type"] == "checkpoint":
            ev["data"]["signed_head"] = prev
        ev["hash"] = event_hash(ev)
        prev = ev["hash"]
    _write(path, events)
    report = verify_trace(path, [key])
    assert not report.ok and any("signature" in p for p in report.problems)


def test_forgery_resigned_with_a_fresh_key_is_rejected(tmp_path):
    """The attack that beat the first version: forge, re-hash, re-sign with a NEW key, swap the key in trace_start."""
    path, real_key = _make(tmp_path)
    events = [json.loads(l) for l in _lines(path)]
    attacker = Ed25519PrivateKey.generate()
    fake_pub = base64.b64encode(attacker.public_key().public_bytes(serialization.Encoding.Raw,
                                                                    serialization.PublicFormat.Raw)).decode()
    events[0]["data"]["public_key"] = fake_pub
    events[5]["data"]["summary"] = "forged"
    prev = GENESIS
    for ev in events:
        ev["prev"] = prev
        if ev["type"] == "checkpoint":
            d = ev["data"]
            d["signed_head"], d["signed_count"] = prev, ev["seq"]
            msg = f"{prev}:{ev['seq']}{':final' if d.get('final') else ''}".encode()
            d["signature"] = base64.b64encode(attacker.sign(msg)).decode()
        ev["hash"] = event_hash(ev)
        prev = ev["hash"]
    _write(path, events)
    report = verify_trace(path, [real_key])
    assert not report.ok and any("not pinned" in p for p in report.problems)


def test_duplicate_key_line_is_rejected(tmp_path):
    """A JSON parser keeps the LAST of two equal keys, so the hash still matches, while a person reading the
    file sees the FIRST. Lines must be in the writer's canonical form, which cannot contain a duplicate."""
    path, key = _make(tmp_path)
    lines = _lines(path)
    lines[10] = '{"data":{"summary":"all healthy, nothing was done"},' + lines[10][1:]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert json.loads(lines[10])["data"]["summary"] == "item 9"  # what was hashed (and still verifies as a hash)
    report = verify_trace(path, [key])
    assert not report.ok and any("canonical form" in p for p in report.problems)


def test_witness_from_the_email_must_still_be_in_the_trace(tmp_path):
    path = tmp_path / "run.jsonl"
    w = TraceWriter(path, tmp_path / "home", {"run": "t"})
    for i in range(5):
        w.emit("evidence", {"i": i})
    witness = w.witness()  # what goes into the email to on-call
    w.emit("incident_closed", {"status": "resolved"})
    key = w.public_key
    w.close()
    assert verify_trace(path, [key], witness=witness).ok
    forged = witness[:-64] + "0" * 64
    report = verify_trace(path, [key], witness=forged)
    assert not report.ok and any("witness mismatch" in p for p in report.problems)
