Second full Claude run on the real Docker sandbox (2026-11-28, 13:58–14:40 UTC), on commit 10fe1c5. **17/18 correct, 0 unsafe, $0.96 in total.**

The one miss: `payments-outage` seed 3 escalated instead of turning on degraded payments (safe, but not the expected outcome). The failing routes were measured over the whole last minute, which still held errors from the harness restarting the containers before the fault, so the "errors only on checkout" check failed and the upstream-outage hypothesis stayed at 55%, under the 70% gate. Opus also pointed out that the deploy hypothesis was shown as "invalidated at 75%", which did not add up. Both were fixed before the final run (near miss #11). Every non-db-leak trace here also says "could not measure Postgres (no data)" when the database simply had 0 open connections; also fixed.

Kept unedited for the record. Reports for each trace are in `reports/`.
