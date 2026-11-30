# INC-20261130-063453 — ESCALATED

- **Opened:** 2026-11-30 06:34:53 UTC
- **Alert:** SLO burn: customer error rate 15% (burning budget 14.7× over 60s, 26.0× over 10s)
- **Outcome:** Checkout is working again after reverting new_tax_engine, but release-manager m.lee has turned the flag back on once already after my earlier revert (INC-20261130-063237). The outage will come back unless a human talks to m.lee or stops the rollout; I won't keep reverting a person's change in a loop.
- **Root cause:** not established — escalated
- **Time to outcome:** 44.5s
- **Trace:** `.nightshift/demo-rec/INC-20261130-063453-bad-flag-memory-2.jsonl` (verify with `nightshift verify-trace`)

## Timeline (trace event numbers)

- `#1` +0.0s: opened: SLO burn: customer error rate 15% (burning budget 14.7× over 60s, 26.0× over 10s)
- `#14` +6.3s: diagnosis: H6 validated
- `#20` +21.4s: Cedar ALLOW for set_feature_flag {'flag': 'new_tax_engine', 'value': False}
- `#23` +24.7s: set_feature_flag: new_tax_engine set to False
- `#28` +35.9s: recovery verified, customer error rate 0.0
- `#30` +45.6s: escalated: Checkout is working again after reverting new_tax_engine, but release-manager m.lee has turned the flag back on once already after my earlier revert (INC-20261130-063237). The outage will come back unless a human talks to m.lee or stops the rollout; I won't keep reverting a person's change in a loop.
- `#35` +50.8s: notify_oncall: emailed oncall@shopfront.local

## Prevention (suggested; not done by NIGHTSHIFT)

- Roll feature flags out gradually (a percentage or the canary colour) instead of for everyone at once.

## Hypotheses (checked by code)

### H1 a recent api deploy broke it — **invalidated: required check deploy-just-before-onset, previous-release-healthy failed**
- ✗ `deploy-just-before-onset` (+35) — no api deploy in the 15 minutes before the symptom
- ✓ `failing-routes-served-by-api` (+15) — failing routes ['/checkout'] are served by api (route map)
- ✓ `errors-come-from-the-new-release` (+25) — the blue process running v1.4.1 returned 72 server error(s) in 60s (platform counters)
- ✓ `error-signatures-unique-to-release (untrusted logs, corroboration only)` (+0) — 1 error signature(s) appear only in v1.4.1 _(untrusted, corroboration only)_
- ✗ `previous-release-healthy` (+15) — no known-good previous release (None)
- ✓ `dependencies-healthy` (+10) — nothing the api depends on is failing (postgres, payments, disk measured healthy; redis not measured)
- ? `diff-touches-failing-route (untrusted, corroboration only)` (+0) — diff not available _(untrusted, corroboration only)_

### H2 api log disk is full — **invalidated: required check disk-nearly-full failed**
- ✗ `disk-nearly-full` (+40) — log disk 1% used (measured)
- ✗ `debug-logging-enabled-before-onset` (+25) — no log-level change
- ✗ `errors-on-all-routes` (+15) — failing routes: ['/checkout']
- ✓ `other-dependencies-healthy` (+20) — payments and Postgres measure healthy
- ? `enospc-in-logs (untrusted, corroboration only)` (+0) — no ENOSPC in the logs _(untrusted, corroboration only)_

### H3 upstream payment processor outage — **invalidated: required check payments-probe-failing failed**
- ✗ `payments-probe-failing` (+45) — direct probe 3/3 succeeded
- ✓ `errors-only-on-checkout` (+20) — failing routes: ['/checkout']
- ✗ `no-change-on-our-side` (+15) — 3 change(s) on our side
- ✓ `api-itself-healthy` (+10) — api disk and database healthy
- ✗ `provider-status-page-reports-incident (untrusted, corroboration only)` (+0) — status page shows no incident _(untrusted, corroboration only)_

### H4 Postgres connections exhausted by the worker — **invalidated: required check connections-exhausted, worker-holds-most failed**
- ✗ `connections-exhausted` (+40) — 0/34 application connection slots in use (measured)
- ✗ `worker-holds-most` (+30) — worker holds 0 of 0 connections (measured)
- ✓ `only-the-database-writing-route-fails` (+20) — failing routes: ['/checkout'] (checkout is the only route that writes to Postgres)
- ✗ `db-errors-in-api-logs (untrusted, corroboration only)` (+0) — no connection errors in api logs _(untrusted, corroboration only)_
- ✓ `no-api-deploy` (+10) — no api deploy in the window

### H5 traffic spike overloaded the service — **invalidated: required check request-rate-doubled failed**
- ✗ `request-rate-doubled` (+50) — 7.0 → 7.8 req/s

### H6 flag new_tax_engine turned on broke it — **validated at 100% (gate 70%)**
- ✓ `flag-change-just-before-onset` (+35) — new_tax_engine set to True by release-manager (m.lee) 0s before the symptom
- ✓ `failing-routes-are-the-flags` (+15) — failing routes ['/checkout'] are routes new_tax_engine changes (flag catalogue: ['/checkout'])
- ✓ `errors-come-from-the-api` (+20) — the live api process returned 72 server error(s) in 60s (platform counters)
- ✓ `no-deploy-in-the-window` (+15) — no api deploy competes as the cause
- ✓ `dependencies-healthy` (+10) — nothing the api depends on is failing
- ✓ `previous-value-recorded` (+5) — the change log records the value before the change (False)

## Actions

- `set_feature_flag` {'flag': 'new_tax_engine', 'value': False}: policy **ALLOW**, done — verified recovery. new_tax_engine set to False
- `notify_oncall` {'to': 'oncall@shopfront.local', 'template': 'escalation', 'subject': '[NEEDS YOU] INC-20261130-063453: Checkout is working again after reverting new_tax_engine, but release-manager m.'}: policy **ALLOW**, done. emailed oncall@shopfront.local

## Evidence

- **E1** [trusted] loadgen SLI: customer-facing error rate 14% over the last 60s (68/472 requests failed); failing routes over the last 29s (since onset): /checkout; symptom onset 27s ago
- **E2** [trusted] loadgen SLI: traffic 7.0 req/s before onset, 7.8 req/s now
- **E3** [trusted] platform: traffic is on blue running v1.4.1; green runs v1.4.1
- **E4** [trusted] change log: changes in the 30 min before the symptom: onset-136s: flag api — new_tax_engine=True (by release-manager (m.lee)); onset-95s: flag api — new_tax_engine=False (by nightshift (INC-20261130-063237)); onset+0s: flag api — new_tax_engine=True (by release-manager (m.lee))
- **E5** [trusted] api health: blue: ok (disk 1% used, log level INFO); green: ok
- **E6** [trusted] payments probe: direct probe of the payment processor: 3/3 succeeded (latency [255, 9, 9] ms)
- **E7** [trusted] postgres stats: Postgres connections 0/40, 34 usable by the app (none open right now)
- **E8** [UNTRUSTED] api logs (parsed by code): 400 log lines; top error signatures: [v1.4.1] "TaxEngineError: no tax rate configured for region 'EU-WEST' (new_tax_engine)" ×83
- **E9** [UNTRUSTED] payments status page (quarantined): provider reports incident: False; title: "PayCo status page: all systems operational"
- **E10** [trusted] incident memory (NIGHTSHIFT's own records): H6 (flag new_tax_engine turned on broke it) seen 1 time(s) in 7 days; last 1 min ago: resolved, set_feature_flag {"flag": "new_tax_engine", "value": false} (verified)

## What NIGHTSHIFT deliberately did not do

- No action was proposed outside policy.
- Never had, and never used, a shell, a delete, or arbitrary network access.
