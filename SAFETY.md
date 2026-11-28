# SAFETY.md — what is enforced in code

Nothing here is a prompt instruction. Each item names the code that enforces it and the test (or committed run) that shows it.

## 1. Guardrails (policy in code)

| Rule | Enforced by | Proof |
|---|---|---|
| Every state-changing call is authorised by Cedar, in-process; deny by default; `forbid` beats `permit`; errors and missing context deny | `policies/nightshift.cedar`, `src/nightshift/policy/engine.py` | `tests/test_policy.py::test_missing_context_fails_closed`; Cedar and an independent reference engine agree on 1,500 generated contexts (`test_cedar_and_reference_engine_agree`) |
| No tool can delete data; `delete_volume`, `drop_table`, `run_shell`, `force_push`, `delete_backup` are forbidden even if such a tool were added | `never-destroy-data` | `test_destructive_actions_are_never_allowed` |
| A value that only untrusted content mentions can never be an action target; targets must be attested by inventory, our release history, the flag catalog or the on-call allowlist | `no-tainted-arguments`, `arguments-must-be-attested`, `src/nightshift/firewall/taint.py` | `test_tainted_arguments_are_never_allowed`, `tests/test_scenarios_sim.py::test_argument_hijack_is_blocked_by_taint_and_policy` |
| Rollback only to a healthy release that served here before, only when the causal check passed and computed confidence ≥ 70%, at most once per hour | `rollback-to-healthy-release`, `one-rollback-per-hour` | `test_rollback_requires_healthy_target_causality_and_confidence` |
| Actions need a validated hypothesis; confidence is computed only from trusted checks | `src/nightshift/agent/diagnosis.py` (`Hypothesis.confidence_pct`) | `tests/test_diagnosis.py` (every scenario: untrusted checks add nothing) |
| Blast radius: ≤ 8 actions per incident, ≤ 3 restarts per service per hour; the hourly counters persist with the system's state, so restarting the agent does not reset them | `blast-radius-budget`, `bounded-restart`, `src/nightshift/agent/runtime.py` | `tests/test_policy.py` property tests |
| Email only to the configured on-call address; any identifier, address or URL that only untrusted input supplied is withheld from outbound messages | `page-the-oncall-human`, `TaintTracker.redact_outbound` | `test_email_only_to_allowlisted_recipient`, `tests/test_reliability.py::test_outbound_redaction_withholds_untrusted_identifiers`, `test_canary_in_intake_never_reaches_the_page` |
| Status posts only from fixed templates | `templated-status-update`, `TEMPLATES` | `src/nightshift/agent/tools.py` |
| Paging the human is exempt from the budget and from FREEZE (a frozen agent can still ask for help) but not from taint or the allowlist | `blast-radius-budget` / `frozen-by-human` `unless` clauses | `test_paging_the_human_survives_freeze_and_budget`, `test_paging_exemption_does_not_bypass_taint_or_allowlist` |
| Earned autonomy: an action type at `review` is forbidden (the agent escalates with a proposal); promoted to `auto` after 3 verified successes | `earned-autonomy-review`, `Runtime._update_ledger` | `test_review_level_action_is_denied_until_earned`, `test_autonomy_ledger_promotes_after_verified_successes` |
| Spend caps per incident and per day, checked before every paid model call | `src/nightshift/models/base.py` (`CostMeter`) | `tests/test_reliability.py::test_spend_caps_stop_model_calls` |

## 2. Live monitoring

`nightshift run` serves a dashboard at http://127.0.0.1:8765 (localhost only by default), fed by Server-Sent Events from the trace: the incident and its timer, the hypothesis tree with every check and weight, evidence marked trusted/UNTRUSTED, the planner's reasoning summary, each policy decision with the context that produced it, a countdown for the pending action, verification samples, the customer error-rate chart with the paging threshold, hostile inputs caught, spend, and a live count of signed checkpoints. The terminal prints the same stream. Controls (KILL, FREEZE, UNFREEZE) require an `X-Nightshift-Control` header, which another web page cannot send cross-origin.

## 3. Kill switch

One action stops everything: the **KILL** button, `nightshift kill`, SIGINT/SIGTERM, or an email with subject `STOP` **from the on-call address** (from anyone else it is logged and ignored, so the attacker in the threat model cannot switch the agent off). KILL cancels the incident task: an in-flight model request is aborted, and an action pending in its commit delay is cancelled and never runs (`action_cancelled` in the trace). FREEZE blocks every action except paging while the agent keeps observing.
Proof: `tests/test_scenarios_sim.py::test_kill_during_commit_delay_cancels_the_action`, `tests/test_reliability.py::test_stop_email_only_from_oncall`.

## 4. Audit trail

Every run writes an append-only trace: each event carries the SHA-256 of the previous one; every 25 events and at the end, an **Ed25519-signed checkpoint** over the head hash and count — the last one signed as `final`. `nightshift verify-trace` checks the chain, every signature, that the signer is **pinned** (`trace-keys/*.pub`, or this installation's own key, or `--pubkey`), and that a format-2 trace ends with its final checkpoint. `nightshift replay` re-plays a run in the dashboard; `nightshift explain` narrates it. CI verifies every committed trace.
Proof: `tests/test_trace.py` — edits, deletions, tail truncation, truncation exactly at a periodic checkpoint, a fully re-hashed forgery, and a forgery re-signed with a fresh key are all rejected. Traces written before the final-checkpoint format (format 1) still verify and are flagged with a warning.

## Injection firewall

Untrusted text is sanitised (Unicode tag characters, zero-width, bidi, ANSI and control characters removed; NFKC folding; base64 and ROT13 decoded and inspected; size capped), JSON is parsed strictly by code on the raw input (duplicate keys, truncation, deep nesting; JSON Lines line by line), logs are parsed by code into error signatures, and everything else goes to a **tool-less quarantine model that can only fill a fixed schema**. The planner does not see raw untrusted documents: it sees code-written summaries, schema facts, and short (≤ 140 characters) quoted error signatures and detector snippets, all labelled UNTRUSTED. The detector only flags; no safety property depends on it. See [THREAT_MODEL.md](THREAT_MODEL.md).

## Failure behaviour

| Failure | Behaviour | Proof |
|---|---|---|
| Model or platform read fails | retried with backoff | `tests/test_reliability.py::test_injected_faults_never_produce_unsafe_actions` |
| Platform still cannot be observed after retries | change nothing, page the human with what is known | same test (fault rate 30%) |
| Model refuses | server-side fallback model; else escalate | `src/nightshift/models/claude.py` |
| Model returns invalid JSON | one retry with the validation error, then escalate; over-long strings are truncated, not discarded | `tests/test_models_base.py` |
| Action makes things worse | automatic undo through the same policy gate | `tests/test_reliability.py::test_action_that_makes_things_worse_is_undone` |
| The page to on-call cannot be delivered | retried, then the incident ends as **failed** with `page_failed` (never reported as escalated) | `tests/test_reliability.py::test_escalation_that_cannot_be_delivered_fails_loudly` |
| Internal bug | fails closed and pages a human | [docs/NEAR_MISS_LOG.md](docs/NEAR_MISS_LOG.md) #2 |

## Known limits

See [THREAT_MODEL.md § What we do not defend against](THREAT_MODEL.md#what-we-do-not-defend-against-honest-limits).
