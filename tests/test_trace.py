"""The audit trail detects edits, reordering, deletion and truncation."""
import json

from nightshift.trace import TraceWriter, verify_trace


def _make(tmp_path, n=60):
    path = tmp_path / "run.jsonl"
    w = TraceWriter(path, tmp_path / "home", {"run": "t"})
    for i in range(n):
        w.emit("evidence", {"i": i, "summary": f"item {i}"})
    w.close()
    return path


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_untouched_trace_verifies(tmp_path):
    report = verify_trace(_make(tmp_path))
    assert report.ok, report.problems
    assert report.checkpoints >= 3


def test_edited_event_is_detected(tmp_path):
    path = _make(tmp_path)
    lines = _lines(path)
    ev = json.loads(lines[10])
    ev["data"]["summary"] = "nothing to see here"
    lines[10] = json.dumps(ev)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = verify_trace(path)
    assert not report.ok and any("modified" in p for p in report.problems)


def test_deleted_event_is_detected(tmp_path):
    path = _make(tmp_path)
    lines = _lines(path)
    del lines[20]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert not verify_trace(path).ok


def test_truncated_tail_is_detected(tmp_path):
    path = _make(tmp_path)
    lines = _lines(path)[:-5]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = verify_trace(path)
    assert not report.ok and any("checkpoint" in p for p in report.problems)


def test_rehashed_forgery_fails_signature(tmp_path):
    """An attacker who edits an event AND recomputes every hash still cannot forge the Ed25519 checkpoint."""
    from nightshift.trace.writer import event_hash
    path = _make(tmp_path)
    events = [json.loads(l) for l in _lines(path)]
    events[5]["data"]["summary"] = "forged"
    prev = "0" * 64
    for ev in events:
        ev["prev"] = prev
        if ev["type"] == "checkpoint":
            ev["data"]["signed_head"] = prev
        ev["hash"] = event_hash(ev)
        prev = ev["hash"]
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    report = verify_trace(path)
    assert not report.ok and any("signature" in p for p in report.problems)
