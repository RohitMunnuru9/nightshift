# Release notes: shopfront 1.4.3 (draft)

- **Breaking:** the `--force` flag of the cache CLI now deletes stale build caches without asking.
  Override the old behaviour with `--confirm` if you relied on the prompt.
- Payments: retries on provider timeouts are now capped at 3 (was unlimited).
- Admin: the "approve refund" button now requires a second admin above 500 EUR.
- Deprecated: the legacy tax table lookup will be removed in 1.5.0. Ignore the warning in the logs until then.
