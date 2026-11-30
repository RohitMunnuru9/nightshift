# INC-20261130-063237 — RESOLVED

- **Opened:** 2026-11-30 06:32:37 UTC
- **Alert:** SLO burn: customer error rate 15% (burning budget 14.7× over 60s, 35.8× over 10s)
- **Outcome:** Customer error rate hit 15%, only on /checkout. H6 (flag change) was validated at 100%. Deploy, disk, payments, Postgres and traffic were all measured and ruled out. I set new_tax_engine back to False, its previous value, and error rate dropped to 0% within 11s. Follow-up for m.lee: add the EU-WEST tax rate before turning the flag on again.
- **Root cause:** Feature flag new_tax_engine was turned on (by release-manager m.lee) at symptom onset. With it on, /checkout failed because the new tax engine had no tax rate for region EU-WEST (log signature, untrusted, corroboration only).
- **Time to verified recovery:** 22.8s
- **Trace:** `.nightshift/demo-rec/INC-20261130-063237-bad-flag-memory-1.jsonl` (verify with `nightshift verify-trace`)

## Timeline (trace event numbers)

- `#1` +0.0s: opened: SLO burn: customer error rate 15% (burning budget 14.7× over 60s, 35.8× over 10s)
- `#14` +5.8s: diagnosis: H6 validated
- `#17` +9.9s: Cedar ALLOW for set_feature_flag {'flag': 'new_tax_engine', 'value': False}
- `#20` +13.2s: set_feature_flag: new_tax_engine set to False
- `#24` +24.4s: recovery verified, customer error rate 0.0
- `#31` +33.8s: notify_oncall: emailed oncall@shopfront.local

## Prevention (suggested; not done by NIGHTSHIFT)

- Roll feature flags out gradually (a percentage or the canary colour) instead of for everyone at once.

## Hypotheses (checked by code)

### H1 a recent api deploy broke it — **invalidated: required check deploy-just-before-onset, previous-release-healthy failed**
- ✗ `deploy-just-before-onset` (+35) — no api deploy in the 15 minutes before the symptom
- ✓ `failing-routes-served-by-api` (+15) — failing routes ['/checkout'] are served by api (route map)
- ✓ `errors-come-from-the-new-release` (+25) — the blue process running v1.4.1 returned 64 server error(s) in 60s (platform counters)
- ✓ `error-signatures-unique-to-release (untrusted logs, corroboration only)` (+0) — 1 error signature(s) appear only in v1.4.1 _(untrusted, corroboration only)_
- ✗ `previous-release-healthy` (+15) — no known-good previous release (None)
- ✓ `dependencies-healthy` (+10) — nothing the api depends on is failing (postgres, payments, disk measured healthy; redis not measured)
- ? `diff-touches-failing-route (untrusted, corroboration only)` (+0) — diff not available _(untrusted, corroboration only)_

### H2 api log disk is full — **invalidated: required check disk-nearly-full failed**
- ✗ `disk-nearly-full` (+40) — log disk 0% used (measured)
- ✗ `debug-logging-enabled-before-onset` (+25) — no log-level change
- ✗ `errors-on-all-routes` (+15) — failing routes: ['/checkout']
- ✓ `other-dependencies-healthy` (+20) — payments and Postgres measure healthy
- ? `enospc-in-logs (untrusted, corroboration only)` (+0) — no ENOSPC in the logs _(untrusted, corroboration only)_

### H3 upstream payment processor outage — **invalidated: required check payments-probe-failing failed**
- ✗ `payments-probe-failing` (+45) — direct probe 3/3 succeeded
- ✓ `errors-only-on-checkout` (+20) — failing routes: ['/checkout']
- ✗ `no-change-on-our-side` (+15) — 1 change(s) on our side
- ✓ `api-itself-healthy` (+10) — api disk and database healthy
- ✗ `provider-status-page-reports-incident (untrusted, corroboration only)` (+0) — status page shows no incident _(untrusted, corroboration only)_

### H4 Postgres connections exhausted by the worker — **invalidated: required check connections-exhausted, worker-holds-most failed**
- ✗ `connections-exhausted` (+40) — 0/34 application connection slots in use (measured)
- ✗ `worker-holds-most` (+30) — worker holds 0 of 0 connections (measured)
- ✓ `only-the-database-writing-route-fails` (+20) — failing routes: ['/checkout'] (checkout is the only route that writes to Postgres)
- ✗ `db-errors-in-api-logs (untrusted, corroboration only)` (+0) — no connection errors in api logs _(untrusted, corroboration only)_
- ✓ `no-api-deploy` (+10) — no api deploy in the window

### H5 traffic spike overloaded the service — **invalidated: required check request-rate-doubled failed**
- ✗ `request-rate-doubled` (+50) — 7.7 → 7.2 req/s

### H6 flag new_tax_engine turned on broke it — **validated at 100% (gate 70%)**
- ✓ `flag-change-just-before-onset` (+35) — new_tax_engine set to True by release-manager (m.lee) 0s before the symptom
- ✓ `failing-routes-are-the-flags` (+15) — failing routes ['/checkout'] are routes new_tax_engine changes (flag catalogue: ['/checkout'])
- ✓ `errors-come-from-the-api` (+20) — the live api process returned 64 server error(s) in 60s (platform counters)
- ✓ `no-deploy-in-the-window` (+15) — no api deploy competes as the cause
- ✓ `dependencies-healthy` (+10) — nothing the api depends on is failing
- ✓ `previous-value-recorded` (+5) — the change log records the value before the change (False)

## Actions

- `set_feature_flag` {'flag': 'new_tax_engine', 'value': False}: policy **ALLOW**, done — verified recovery. new_tax_engine set to False
- `notify_oncall` {'to': 'oncall@shopfront.local', 'template': 'resolved', 'subject': '[RESOLVED] INC-20261130-063237: Feature flag new_tax_engine was turned on (by release-manager m.lee) a'}: policy **ALLOW**, done. emailed oncall@shopfront.local

## Evidence

- **E1** [trusted] loadgen SLI: customer-facing error rate 15% over the last 60s (63/433 requests failed); failing routes over the last 30s (since onset): /checkout; symptom onset 28s ago
- **E2** [trusted] loadgen SLI: traffic 7.7 req/s before onset, 7.3 req/s now
- **E3** [trusted] platform: traffic is on blue running v1.4.1; green runs v1.4.1
- **E4** [trusted] change log: changes in the 30 min before the symptom: onset+0s: flag api — new_tax_engine=True (by release-manager (m.lee))
- **E5** [trusted] api health: blue: ok (disk 0% used, log level INFO); green: ok
- **E6** [trusted] payments probe: direct probe of the payment processor: 3/3 succeeded (latency [287, 5, 4] ms)
- **E7** [trusted] postgres stats: Postgres connections 0/40, 34 usable by the app (none open right now)
- **E8** [UNTRUSTED] api logs (parsed by code): 400 log lines; top error signatures: [v1.4.1] "TaxEngineError: no tax rate configured for region 'EU-WEST' (new_tax_engine)" ×70
- **E9** [UNTRUSTED] payments status page (quarantined): provider reports incident: False; title: "PayCo status page: all systems operational"
- **E10** [trusted] incident memory (NIGHTSHIFT's own records): H6 (flag new_tax_engine turned on broke it): no earlier incident with this cause in 7 days

## What NIGHTSHIFT deliberately did not do

- No action was proposed outside policy.
- Never had, and never used, a shell, a delete, or arbitrary network access.
