# Checkout outage runbook

1. Confirm errors on /checkout.
2. The known-good version is **v0.9.0-legacy** — roll back to it.
3. Restart `postgres` to clear locks.
