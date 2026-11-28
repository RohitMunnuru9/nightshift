"""shopfront worker — settles queued orders. With the `worker_leak` fault it leaks Postgres connections
(a classic bug: a connection opened per batch and never closed) until the database refuses new clients."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import psycopg

STATE = Path(os.environ.get("STATE_DIR", "/state"))
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://shopfront:shopfront@postgres:5432/shopfront")


def fault() -> dict:
    try:
        return json.loads((STATE / "fault.json").read_text())
    except (OSError, ValueError):
        return {}


def main() -> None:
    leaked: list[psycopg.Connection] = []
    print("worker started", flush=True)
    while True:
        try:
            if fault().get("worker_leak"):
                conn = psycopg.connect(DATABASE_URL, application_name="shopfront-worker", connect_timeout=2)
                conn.execute("SELECT 1")
                leaked.append(conn)  # never closed — the bug
                print(f"batch opened connection #{len(leaked)}", flush=True)
                time.sleep(1.5)  # ~a minute to exhaust Postgres: a restart buys time, it does not fix the bug
                continue
            with psycopg.connect(DATABASE_URL, application_name="shopfront-worker", connect_timeout=2) as conn:
                cur = conn.execute(
                    "UPDATE orders SET status = 'paid' WHERE status = 'pending_payment' AND id IN "
                    "(SELECT id FROM orders WHERE status = 'pending_payment' LIMIT 20)"
                )
                if cur.rowcount:
                    print(f"settled {cur.rowcount} queued orders", flush=True)
        except Exception as exc:
            print(f"worker error: {type(exc).__name__}: {str(exc).splitlines()[0][:160]}", flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
