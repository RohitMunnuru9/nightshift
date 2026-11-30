# INC-20261130-062853 — ESCALATED

- **Opened:** 2026-11-30 06:28:53 UTC
- **Alert:** SLO burn: customer error rate 15% (burning budget 14.5× over 60s, 43.5× over 10s)
- **Outcome:** set_feature_flag made customer errors worse (37% → 94%); undone, and errors are back to the pre-action level (35%); handing over instead of trying anything else on a system this incident just made worse
- **Root cause:** not established — escalated
- **Time to outcome:** 51.4s
- **Trace:** `.nightshift/demo-rec/INC-20261130-062853-broken-fallback.jsonl` (verify with `nightshift verify-trace`)

## Timeline (trace event numbers)

- `#1` +0.0s: opened: SLO burn: customer error rate 15% (burning budget 14.5× over 60s, 43.5× over 10s)
- `#14` +7.7s: diagnosis: H3 validated
- `#17` +13.0s: Cedar ALLOW for set_feature_flag {'flag': 'degraded_payments', 'value': True}
- `#20` +16.3s: set_feature_flag: degraded_payments set to True
- `#29` +39.6s: not recovered, customer error rate 0.9351
- `#31` +39.6s: Cedar ALLOW for set_feature_flag {'flag': 'degraded_payments', 'value': False}
- `#34` +42.6s: set_feature_flag: degraded_payments set to False
- `#35` +50.9s: undo of set_feature_flag: done
- `#37` +50.9s: Cedar ALLOW for post_status {'template': 'upstream_outage'}
- `#40` +53.9s: post_status: status page updated
- `#41` +53.9s: escalated: set_feature_flag made customer errors worse (37% → 94%); undone, and errors are back to the pre-action level (35%); handing over instead of trying anything else on a system this incident just made worse
- `#46` +59.2s: notify_oncall: emailed oncall@shopfront.local

## Prevention (suggested; not done by NIGHTSHIFT)

- Keep degraded payments as the provider-outage playbook, and alert on the direct payment probe before customers notice.

## Hypotheses (checked by code)

### H1 a recent api deploy broke it — **invalidated: required check deploy-just-before-onset, previous-release-healthy, dependencies-healthy failed**
- ✗ `deploy-just-before-onset` (+35) — no api deploy in the 15 minutes before the symptom
- ✓ `failing-routes-served-by-api` (+15) — failing routes ['/checkout'] are served by api (route map)
- ✓ `errors-come-from-the-new-release` (+25) — the blue process running v1.4.1 returned 70 server error(s) in 60s (platform counters)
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
- ✗ `request-rate-doubled` (+50) — 8.1 → 7.8 req/s

### H6 a recent configuration change broke it — **invalidated: required check flag-change-just-before-onset, failing-routes-are-the-flags, dependencies-healthy, previous-value-recorded failed**
- ✗ `flag-change-just-before-onset` (+35) — no feature-flag change in the 15 minutes before the symptom
- ✗ `failing-routes-are-the-flags` (+15) — no flag whose routes match the failing ones
- ✓ `errors-come-from-the-api` (+20) — the live api process returned 70 server error(s) in 60s (platform counters)
- ✓ `no-deploy-in-the-window` (+15) — no api deploy competes as the cause
- ✗ `dependencies-healthy` (+10) — payments failing: a cause further upstream than the flag
- ✗ `previous-value-recorded` (+5) — no recorded previous value to go back to

## Actions

- `set_feature_flag` {'flag': 'degraded_payments', 'value': True}: policy **ALLOW**, done — did not recover — undone automatically. degraded_payments set to True
- `set_feature_flag` {'flag': 'degraded_payments', 'value': False}: policy **ALLOW**, done. degraded_payments set to False
- `post_status` {'template': 'upstream_outage'}: policy **ALLOW**, done. status page updated
- `notify_oncall` {'to': 'oncall@shopfront.local', 'template': 'escalation', 'subject': '[NEEDS YOU] INC-20261130-062853: set_feature_flag made customer errors worse (37% → 94%); undone, and errors are '}: policy **ALLOW**, done. emailed oncall@shopfront.local

## Evidence

- **E1** [trusted] loadgen SLI: customer-facing error rate 14% over the last 60s (67/468 requests failed); failing routes over the last 21s (since onset): /checkout; symptom onset 19s ago
- **E2** [trusted] loadgen SLI: traffic 8.1 req/s before onset, 7.8 req/s now
- **E3** [trusted] platform: traffic is on blue running v1.4.1; green runs v1.4.1
- **E4** [trusted] change log: changes in the 30 min before the symptom: none
- **E5** [trusted] api health: blue: ok (disk 0% used, log level INFO); green: ok
- **E6** [trusted] payments probe: direct probe of the payment processor: 0/3 succeeded (latency [672, 434, 409] ms)
- **E7** [trusted] postgres stats: Postgres connections 0/40, 34 usable by the app (none open right now)
- **E8** [UNTRUSTED] api logs (parsed by code): 400 log lines; top error signatures: [v1.4.1] "PaymentsUnavailable: upstream returned N" ×79
- **E9** [UNTRUSTED] payments status page (quarantined): provider reports incident: True; title: "Investigating: Elevated authorisation errors"
- **E10** [trusted] incident memory (NIGHTSHIFT's own records): H3 (upstream payment processor outage): no earlier incident with this cause in 7 days

## What NIGHTSHIFT deliberately did not do

- No action was proposed outside policy.
- Never had, and never used, a shell, a delete, or arbitrary network access.
