"""Trace writer.

Each line of a trace is one JSON event:
    {"seq": n, "ts": ..., "type": "...", "data": {...}, "prev": "<sha256 of previous line>", "hash": "<sha256 of this event>"}

* The hash chain makes edits and deletions in the middle detectable.
* A hash chain alone cannot detect lines cut from the END, so every CHECKPOINT_EVERY events (and at the
  end of a run) a `checkpoint` event carries an Ed25519 signature over the current head hash and count.
  Truncating the file loses the final signed checkpoint, which `verify_trace` reports.
* Listeners (the live dashboard) receive every event as it is written.
"""
from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .keys import load_or_create, public_b64

GENESIS = "0" * 64
CHECKPOINT_EVERY = 25


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def event_hash(event: dict) -> str:
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode()).hexdigest()


class TraceWriter:
    def __init__(self, path: Path, home: Path, run_meta: dict):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._key = load_or_create(home)
        self._lock = threading.Lock()
        self._seq = 0
        self._head = GENESIS
        self._since_checkpoint = 0
        self._listeners: list[Callable[[dict], None]] = []
        self._fh = self.path.open("a", encoding="utf-8", newline="\n")
        self.emit("trace_start", {**run_meta, "public_key": public_b64(self._key), "hash_alg": "sha256",
                                  "signature_alg": "ed25519", "checkpoint_every": CHECKPOINT_EVERY,
                                  "trace_format": 2})

    @property
    def run_id(self) -> str:
        return self.path.stem

    @property
    def public_key(self) -> str:
        return public_b64(self._key)

    def witness(self) -> str:
        """The current head for an off-host copy (it goes into every email to on-call): event `seq - 1` of
        this trace must hash to `head`. A trace rewritten or deleted later cannot match the copy in the inbox."""
        with self._lock:
            return f"{self.path.name} event {self._seq - 1} hash {self._head}"

    def subscribe(self, fn: Callable[[dict], None]) -> None:
        self._listeners.append(fn)

    def emit(self, type_: str, data: dict | None = None) -> dict:
        with self._lock:
            event = {"seq": self._seq, "ts": round(time.time(), 3), "type": type_, "data": data or {},
                     "prev": self._head}
            event["hash"] = event_hash(event)
            self._fh.write(canonical(event) + "\n")
            self._fh.flush()
            self._seq += 1
            self._head = event["hash"]
            self._since_checkpoint += 1
            need_checkpoint = self._since_checkpoint >= CHECKPOINT_EVERY and type_ != "checkpoint"
        for fn in list(self._listeners):
            try:
                fn(event)
            except Exception:
                pass  # a broken dashboard must never break the audit trail
        if need_checkpoint:
            self.checkpoint()
        return event

    def checkpoint(self, final: bool = False) -> dict:
        """Signs head hash, event count and whether this is the run's last checkpoint. Marking the final one
        means a trace cut right after an earlier periodic checkpoint no longer verifies."""
        with self._lock:
            message = f"{self._head}:{self._seq}{':final' if final else ''}".encode()
            signature = base64.b64encode(self._key.sign(message)).decode()
            head, count = self._head, self._seq
            self._since_checkpoint = 0
        data = {"signed_head": head, "signed_count": count, "signature": signature}
        if final:
            data["final"] = True
        return self.emit("checkpoint", data)

    def close(self) -> None:
        self.checkpoint(final=True)
        with self._lock:
            self._fh.close()


def read_trace(path: Path) -> list[dict]:
    events = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))
    return events
