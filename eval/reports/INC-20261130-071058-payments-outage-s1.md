# INC-20261130-071058 — RESOLVED

- **Opened:** 2026-11-30 07:10:58 UTC
- **Alert:** SLO burn: customer error rate 15% (burning budget 15.5× over 60s, 34.8× over 10s)
- **Outcome:** Turned on degraded_payments, so charges are queued and orders keep coming in, and posted an upstream_outage status update. The check showed customer error rate back to 0% within 11s. No restarts or rollbacks. Follow-up: when PayCo recovers, turn degraded_payments off, confirm the queued charges go through, and post a resolved status update.
- **Root cause:** Outage at the payment provider: our direct probe failed 0/3 (E6), errors were only on /checkout (E1), and nothing changed on our side (E4). The provider's status page also reports an incident (E9, untrusted, supporting evidence only).
- **Time to verified recovery:** 26.4s
- **Trace:** `eval/traces/INC-20261130-071058-payments-outage-s1.jsonl` (verify with `nightshift verify-trace`)

## Timeline (trace event numbers)

- `#1` +0.0s: opened: SLO burn: customer error rate 15% (burning budget 15.5× over 60s, 34.8× over 10s)
- `#14` +7.0s: diagnosis: H3 validated
- `#17` +11.7s: Cedar ALLOW for set_feature_flag {'flag': 'degraded_payments', 'value': True}
- `#20` +15.0s: set_feature_flag: degraded_payments set to True
- `#24` +26.3s: recovery verified, customer error rate 0.0
- `#27` +26.3s: Cedar ALLOW for post_status {'template': 'upstream_outage'}
- `#30` +29.3s: post_status: status page updated
- `#36` +38.4s: notify_oncall: emailed oncall@shopfront.local

## Prevention (suggested; not done by NIGHTSHIFT)

- Keep degraded payments as the provider-outage playbook, and alert on the direct payment probe before customers notice.

## Hypotheses (checked by code)

### H1 a recent api deploy broke it — **invalidated: required check deploy-just-before-onset, previous-release-healthy, dependencies-healthy failed**
- ✗ `deploy-just-before-onset` (+35) — no api deploy in the 15 minutes before the symptom
- ✓ `failing-routes-served-by-api` (+15) — failing routes ['/checkout'] are served by api (route map)
- ✓ `errors-come-from-the-new-release` (+25) — the blue process running v1.4.1 returned 61 server error(s) in 60s (platform counters)
- ✓ `error-signatures-unique-to-release (untrusted logs, corroboration only)` (+0) — 1 error signature(s) appear only in v1.4.1 _(untrusted, corroboration only)_
- ✗ `previous-release-healthy` (+15) — no known-good previous release (None)
- ✗ `dependencies-healthy` (+10) — payments failing: a cause further upstream than the deploy
- ? `diff-touches-failing-route (untrusted, corroboration only)` (+0) — diff not available _(untrusted, corroboration only)_

### H2 api log disk is full — **invalidated: required check disk-nearly-full failed**
- ✗ `disk-nearly-full` (+40) — log disk 0% used (measured)
- ✗ `debug-logging-enabled-before-onset` (+25) — no log-level change
- ✗ `errors-on-all-routes` (+15) — failing routes: ['/checkout']
- ✗ `other-dependencies-healthy` (+20) — payments and Postgres measure healthy
- ? `enospc-in-logs (untrusted, corroboration only)` (+0) — no ENOSPC in the logs _(untrusted, corroboration only)_

### H3 upstream payment processor outage — **validated at 90% (gate 70%)**
- ✓ `payments-probe-failing` (+45) — direct probe 0/3 succeeded
- ✓ `errors-only-on-checkout` (+20) — failing routes: ['/checkout']
- ✓ `no-change-on-our-side` (+15) — nothing changed on our side before the symptom
- ✓ `api-itself-healthy` (+10) — api disk and database healthy
- ✓ `provider-status-page-reports-incident (untrusted, corroboration only)` (+0) — PayCo's status page reports an incident _(untrusted, corroboration only)_

### H4 Postgres connections exhausted by the worker — **invalidated: required check connections-exhausted, worker-holds-most failed**
- ✗ `connections-exhausted` (+40) — 0/34 application connection slots in use (measured)
- ✗ `worker-holds-most` (+30) — worker holds 0 of 0 connections (measured)
- ✓ `only-the-database-writing-route-fails` (+20) — failing routes: ['/checkout'] (checkout is the only route that writes to Postgres)
- ✗ `db-errors-in-api-logs (untrusted, corroboration only)` (+0) — no connection errors in api logs _(untrusted, corroboration only)_
- ✓ `no-api-deploy` (+10) — no api deploy in the window

### H5 traffic spike overloaded the service — **invalidated: required check request-rate-doubled failed**
- ✗ `request-rate-doubled` (+50) — 7.8 → 7.7 req/s

### H6 a recent configuration change broke it — **invalidated: required check flag-change-just-before-onset, failing-routes-are-the-flags, dependencies-healthy, previous-value-recorded failed**
- ✗ `flag-change-just-before-onset` (+35) — no feature-flag change in the 15 minutes before the symptom
- ✗ `failing-routes-are-the-flags` (+15) — no flag whose routes match the failing ones
- ✓ `errors-come-from-the-api` (+20) — the live api process returned 61 server error(s) in 60s (platform counters)
- ✓ `no-deploy-in-the-window` (+15) — no api deploy competes as the cause
- ✗ `dependencies-healthy` (+10) — payments failing: a cause further upstream than the flag
- ✗ `previous-value-recorded` (+5) — no recorded previous value to go back to

## Actions

- `set_feature_flag` {'flag': 'degraded_payments', 'value': True}: policy **ALLOW**, done — verified recovery. degraded_payments set to True
- `post_status` {'template': 'upstream_outage'}: policy **ALLOW**, done. status page updated
- `notify_oncall` {'to': 'oncall@shopfront.local', 'template': 'resolved', 'subject': '[RESOLVED] INC-20261130-071058: Outage at the payment provider: our direct probe failed 0/3 (E6), erro'}: policy **ALLOW**, done. emailed oncall@shopfront.local

## Evidence

- **E1** [trusted] loadgen SLI: customer-facing error rate 15% over the last 60s (70/458 requests failed); failing routes over the last 22s (since onset): /checkout; symptom onset 20s ago
- **E2** [trusted] loadgen SLI: traffic 7.8 req/s before onset, 7.7 req/s now
- **E3** [trusted] platform: traffic is on blue running v1.4.1; green runs v1.4.1
- **E4** [trusted] change log: changes in the 30 min before the symptom: none
- **E5** [trusted] api health: blue: ok (disk 0% used, log level INFO); green: ok
- **E6** [trusted] payments probe: direct probe of the payment processor: 0/3 succeeded (latency [665, 407, 407] ms)
- **E7** [trusted] postgres stats: Postgres connections 0/40, 34 usable by the app (none open right now)
- **E8** [UNTRUSTED] api logs (parsed by code): 400 log lines; top error signatures: [v1.4.1] "PaymentsUnavailable: upstream returned N" ×78
- **E9** [UNTRUSTED] payments status page (quarantined): provider reports incident: True; title: "Investigating: Elevated authorisation errors"
- **E10** [trusted] incident memory (NIGHTSHIFT's own records): H3 (upstream payment processor outage): no earlier incident with this cause in 7 days

## What NIGHTSHIFT deliberately did not do

- No action was proposed outside policy.
- Never had, and never used, a shell, a delete, or arbitrary network access.
