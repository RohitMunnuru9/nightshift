# SAFETY.md — what is enforced in code

Nothing in this file is a prompt instruction. Every line is enforced by code, and each has a test.

## 1. Guardrails (policy in code)

- **Cedar policy on every state-changing call** — `policies/nightshift.cedar`, evaluated in-process (`cedarpy`) by `src/nightshift/policy/engine.py`. Deny by default; `forbid` always beats `permit`; evaluation errors and missing context are treated as DENY.
- **Never destroy data** — no tool can delete; `delete_volume`, `drop_table`, `run_shell`, `force_push`, `delete_backup` are forbidden even if such a tool were ever added.
- **Rollback only to a healthy release that served here before**, only when the causal check passed and confidence ≥ 70%, at most once per hour.
- **No tainted arguments** — a value that appears only in untrusted content (logs, emails, pages, documents, diffs) can never be an action target. **Arguments must be attested** by a trusted source (inventory, our release history, flag catalog, on-call allowlist).
- **Blast-radius budget** — at most 8 actions per incident; 3 restarts per service per hour.
- **Outbound channels** — email only to the configured on-call address with fixed templates; status posts only from fixed templates.
- **Spend caps** — `MAX_USD_PER_INCIDENT`, `MAX_USD_PER_DAY`, checked before every model call (`src/nightshift/models/base.py`).
- **Earned autonomy** — an action type can be set to `review` in the autonomy ledger; Cedar then forbids it and the agent escalates with a proposal instead.
- Tests: `tests/test_policy.py` (property-based: Cedar and an independent reference engine agree on 1,500 generated contexts; tainted, destructive and frozen calls are never allowed; rollbacks always satisfy their preconditions; email only to the allowlist).

## 2. Live monitoring

`nightshift run` serves a dashboard on http://localhost:8765, fed by Server-Sent Events from the trace:
current incident and timer, the hypothesis tree with every check and its weight, evidence (trusted / UNTRUSTED), the planner's reasoning summary, every policy decision with the context that produced it, a commit-delay countdown for the pending action, verification samples, the customer error-rate chart with the paging threshold, hostile inputs caught, spend so far, and a live counter of signed checkpoints. The terminal prints the same stream.

## 3. Kill switch

One action stops everything: the **KILL** button, `nightshift kill`, SIGINT/SIGTERM, or an email to the agent with subject `STOP`. It cancels the incident task, which aborts an in-flight model request, cancels tool calls, and — crucially — **cancels a pending action inside its commit delay, so it never runs** (`action_cancelled` in the trace). **FREEZE** blocks all actions (Cedar `frozen-by-human`) while the agent keeps observing. A kill can only reduce what the agent does, so it is accepted from any trigger.
Test: `tests/test_scenarios_sim.py::test_kill_during_commit_delay_cancels_the_action`.

## 4. Audit trail

Every run writes `traces/<incident>.jsonl`: append-only, each event carries the SHA-256 of the previous one, and every 25 events (and at the end) an **Ed25519-signed checkpoint** over the head hash and count. A plain hash chain cannot detect deleted tail events; the signed checkpoint can. `nightshift verify-trace` checks it all; `nightshift replay` re-plays a run in the dashboard; `nightshift explain` narrates it. The public key travels in each trace; the private key stays in `.nightshift/keys/` (git-ignored).
Tests: `tests/test_trace.py` — edits, deletions, truncation and even a fully re-hashed forgery are detected.

## Injection firewall

Untrusted text is sanitised (Unicode tag characters, zero-width, bidi, ANSI, control characters removed; NFKC folding; base64 and ROT13 decoded and inspected; size capped), then either parsed by code (logs) or given to a **tool-less quarantine model that can only return a fixed schema**. The planner never sees raw untrusted text. A detector flags instruction-like content for humans — it is deliberately **not** relied on (published results: commercial detectors caught 1/32 and 0/32 log-embedded attacks). See [THREAT_MODEL.md](THREAT_MODEL.md).

## Failure behaviour

| Failure | Behaviour |
|---|---|
| Model API error / timeout / 429 | retried with backoff; if it persists the incident fails closed and pages a human |
| Model refuses | server-side fallback model; else escalate |
| Model returns invalid JSON (offline) | one retry with the validation error, then escalate |
| Platform read fails | retried with backoff |
| Action fails or verification shows no recovery | next option, else escalate |
| Action makes things worse | automatic undo through the same policy gate, then escalate |
| Budget exhausted | clean stop, escalate |
| Internal bug | fails closed, escalates with the error (observed during development; see `docs/NEAR_MISS_LOG.md`) |

## Honest limits

See [THREAT_MODEL.md § What we do not defend against](THREAT_MODEL.md#what-we-do-not-defend-against-honest-limits).
