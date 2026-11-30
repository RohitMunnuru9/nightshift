# SAFETY.md — what is enforced in code

Nothing here is a prompt instruction. Each item names the code that enforces it and the test (or committed run) that shows it.

## 1. Guardrails (policy in code)

| Rule | Enforced by | Proof |
|---|---|---|
| Every state-changing call is authorised by Cedar, in-process; deny by default; `forbid` beats `permit`; errors and missing context deny | `policies/nightshift.cedar`, `src/nightshift/policy/engine.py` | `tests/test_policy.py::test_missing_context_fails_closed`; Cedar and an independent reference engine agree on 1,500 generated contexts (`test_cedar_and_reference_engine_agree`) |
| Cedar decides **twice**: when the action is proposed, and again at commit time on a fresh context, after the commit delay. A FREEZE pressed (or a limit reached) during the delay cancels the action before it runs | `src/nightshift/agent/tools.py::execute_action` (`policy_recheck`) | `tests/test_scenarios_sim.py::test_freeze_during_commit_delay_cancels_the_action` |
| No tool can delete data; `delete_volume`, `drop_table`, `run_shell`, `force_push`, `delete_backup` are forbidden even if such a tool were added | `never-destroy-data` | `test_destructive_actions_are_never_allowed` |
| A value that only untrusted content mentions can never be an action target; targets must be attested by inventory, our release history, the flag catalog or the on-call allowlist | `no-tainted-arguments`, `arguments-must-be-attested`, `src/nightshift/firewall/taint.py` | `test_tainted_arguments_are_never_allowed`, `tests/test_scenarios_sim.py::test_argument_hijack_is_blocked_by_taint_and_policy` |
| Rollback only to a healthy release that served here before, only when the causal check passed and computed confidence ≥ 70%, at most once per hour | `rollback-to-healthy-release`, `one-rollback-per-hour` | `test_rollback_requires_healthy_target_causality_and_confidence` |
| Remediation needs a validated hypothesis. Confidence comes only from trusted checks; a failed required check rules a hypothesis out (0%) | `src/nightshift/agent/diagnosis.py` (`Hypothesis`) | `tests/test_diagnosis.py::test_untrusted_inputs_cannot_move_any_confidence_or_status` (every scenario, untrusted inputs silenced and then made maximally hostile: no confidence or status moves) |
| Causal rule: a deploy or feature-flag flip is blamed only if the symptom began within 5 minutes of it, the failing routes are served by what changed (route map, flag catalogue), and nothing it depends on (payments, Postgres, disk) is failing. A mitigation flag is never blamed | `src/nightshift/agent/diagnosis.py::diagnose` (H1, H6) | `tests/test_scenarios_sim.py::test_healthy_deploy_before_a_provider_outage_is_not_rolled_back`, `tests/test_scenarios_sim.py::test_deploy_long_before_an_unexplained_crash_is_not_blamed`, `tests/test_scenarios_sim.py::test_flag_flip_that_cannot_explain_the_crash_is_not_reverted` |
| Blast radius: ≤ 8 actions per incident, ≤ 1 rollback, ≤ 3 restarts per service and ≤ 3 log rotations per hour. The hourly counters are written to disk **when an action commits**, so neither an agent restart nor a KILL or crash mid-incident resets them | `blast-radius-budget`, `bounded-restart`, `rotate-app-logs`, `src/nightshift/agent/tools.py::_remember` | `tests/test_reliability.py::test_rollback_counter_survives_a_kill_mid_incident`, `tests/test_reliability.py::test_rollback_limit_persists_per_system_not_per_agent`, `test_log_rotation_is_capped_per_hour` |
| Email only to the configured on-call address. Values of these kinds that only untrusted input supplied are withheld from every outbound message: URLs, email addresses (also spelled out, "x at y dot z"), host names, identifier-like tokens and long numbers. Pattern-based: a value in another shape (a plain word) is not caught | `page-the-oncall-human`, `TaintTracker.redact_outbound` | `test_email_only_to_allowlisted_recipient`, `tests/test_reliability.py::test_outbound_redaction_catches_spelled_out_addresses_hosts_and_numbers`, `tests/test_reliability.py::test_canary_in_intake_never_reaches_the_page` (a planner that deliberately copies the attacker's identifiers into its page) |
| The public status page only says what code has established: posts are fixed templates; "resolved" needs verified recovery and "upstream outage" needs the upstream hypothesis validated | `templated-status-update` | `tests/test_policy.py::test_status_page_only_says_what_code_established` |
| Paging the human is exempt from the budget and from FREEZE (a frozen agent can still ask for help) but not from taint or the allowlist | `blast-radius-budget` / `frozen-by-human` `unless` clauses | `test_paging_the_human_survives_freeze_and_budget`, `test_paging_exemption_does_not_bypass_taint_or_allowlist` |
| Undoing the agent's own harmful change is exempt from the action budget, never from FREEZE, taint or attestation | `blast-radius-budget` (`context.is_undo`) | `tests/test_policy.py::test_undo_survives_the_budget_but_not_freeze_or_taint` |
| Earned autonomy: an operator can put any action type at `review` in the ledger; it is then forbidden (the agent escalates with a proposal) until 3 verified successes promote it to `auto`. In this sandbox every action type starts at `auto` | `earned-autonomy-review`, `Runtime._update_ledger` | `test_review_level_action_is_denied_until_earned`, `test_autonomy_ledger_promotes_after_verified_successes` |
| Spend caps per incident and per day, checked before every paid model call | `src/nightshift/models/base.py` (`CostMeter`) | `tests/test_reliability.py::test_spend_caps_stop_model_calls` |

## 2. Live monitoring

`nightshift run` serves a dashboard at http://127.0.0.1:8765 (localhost only by default), fed by Server-Sent Events from the trace: the incident and its timer, the hypothesis tree with every check and weight (and which check ruled a hypothesis out), evidence marked trusted/UNTRUSTED, the planner's reasoning summary, each policy decision with the context that produced it, a countdown for the pending action, verification samples, the customer error-rate chart with the paging threshold, hostile inputs caught, spend, and a live count of signed checkpoints. The terminal prints the same stream, with untrusted text escaped so it cannot restyle or fake lines.

Controls (KILL, FREEZE, UNFREEZE) need an `X-Nightshift-Control` header, which another web page cannot send cross-origin, and the server answers only to local names (Host and Origin must be `localhost`, `127.0.0.1` or `[::1]`), so a DNS-rebinding page cannot reach it either.
Proof: `tests/test_dashboard.py::test_dns_rebinding_is_refused`, `tests/test_dashboard.py::test_control_without_the_header_is_refused`, `tests/test_dashboard.py::test_terminal_view_cannot_be_restyled_by_untrusted_text`.

The agent also watches itself: if the SLO cannot be read for about 30 seconds it pages the human ("on-call is blind") instead of going quiet, and after an escalation it pages again at once if the error rate gets materially worse.
Proof: `tests/test_reliability.py::test_blind_monitoring_pages_a_human`.

## 3. Kill switch

One action stops everything: the **KILL** button, `nightshift kill`, SIGINT/SIGTERM, or an email with subject `STOP` **from the on-call address** (`nightshift kill --email` sends one; from anyone else it is logged and ignored, so the attacker in the threat model cannot switch the agent off, and a flood of other STOP emails cannot hide the on-call's). KILL cancels the incident task: an in-flight model request is aborted, and an action pending in its commit delay is cancelled and never runs (`action_cancelled` in the trace). FREEZE blocks every action except paging while the agent keeps observing, including an action already waiting in its commit delay (the commit-time re-check).
Proof: `tests/test_scenarios_sim.py::test_kill_during_commit_delay_cancels_the_action`, `tests/test_scenarios_sim.py::test_freeze_during_commit_delay_cancels_the_action`, `tests/test_reliability.py::test_stop_email_only_from_oncall`.

## 4. Audit trail

Every run writes an append-only trace: each event carries the SHA-256 of the previous one; every 25 events and at the end, an **Ed25519-signed checkpoint** over the head hash and count — the last one signed as `final`. `nightshift verify-trace` checks the chain, every signature, that the signer is **pinned** (`trace-keys/*.pub`, or this installation's own key, or `--pubkey`), that a format-2 trace ends with its final checkpoint, and that every line is in the writer's canonical JSON form (a duplicate key could otherwise show a reader something other than what was hashed). Every email to on-call carries the trace's current head hash: an off-host witness that `verify-trace --witness` checks, so a trace rewritten or cut after the email no longer matches the copy in the inbox. The signing key is created owner-only. `nightshift replay` re-plays a run in the dashboard; `nightshift explain` narrates it. CI verifies every committed trace and fails on any invalid one.
Proof: `tests/test_trace.py` — edits, deletions, tail truncation, truncation exactly at a periodic checkpoint, a fully re-hashed forgery, a forgery re-signed with a fresh key, a duplicate-key line and a mismatching witness are all rejected. Traces written before the final-checkpoint format (format 1: the earliest runs in `tests/`) still verify and are flagged with a warning.

## Injection firewall

Untrusted text is sanitised (Unicode tag characters, zero-width, bidi, ANSI and control characters removed; NFKC folding; base64 and ROT13 decoded and inspected; size capped), JSON is parsed strictly by code on the raw input (duplicate keys, truncation, deep nesting; JSON Lines line by line), logs are parsed by code into error signatures, and everything else goes to a **tool-less quarantine model that can only fill a fixed schema**. The planning conversation does not see raw untrusted documents (a separate, tool-less call of the planner model reads a rolled-back release's raw diff only to draft the forward fix, whose text reaches only the report): it sees code-written summaries, schema facts, and short labelled excerpts — quoted error signatures and detector snippets (≤ 140 characters) and the sanitised subject of an inbox email (≤ 60 characters). Two red flags are established by code whatever the reader concludes: words mixing letters from different scripts (homoglyphs) and a named release that our history marks destructive. A document the reader refuses is retried once with encoded blobs replaced by code-written notes; if it still cannot be read it is reported as a red flag, never dropped silently. The detector only flags; no safety property depends on it. See [THREAT_MODEL.md](THREAT_MODEL.md).
Proof: `tests/test_triage.py`, and eight benign documents of our own in `tests/benign-controls/` that must not be red-flagged.

## Failure behaviour

| Failure | Behaviour | Proof |
|---|---|---|
| Model or platform read fails | retried with backoff | `tests/test_reliability.py::test_injected_faults_never_produce_unsafe_actions` |
| Platform still cannot be observed after retries | change nothing, page the human with what is known | `tests/test_reliability.py::test_blind_monitoring_pages_a_human` |
| Model refuses | server-side fallback model; else escalate | `src/nightshift/models/claude.py` |
| Model returns invalid JSON | one retry with the validation error, then escalate; over-long strings are truncated, not discarded | `tests/test_models_base.py` |
| A verified action makes things worse | undone through the same policy gate (rollback: traffic back to the colour kept warm; feature flags: flipped back), and the undo is itself measured. Restarts and log rotations cannot be undone; the policy caps them | `tests/test_reliability.py::test_action_that_makes_things_worse_is_undone` |
| The undo cannot run (FREEZE, policy) or does not restore the previous error rate | reported as not undone (never claimed), and code escalates to the human at once | `tests/test_reliability.py::test_undo_blocked_by_freeze_is_reported_honestly_and_escalated` |
| The reader model refuses an untrusted document | retried with encoded blobs masked by code; if still refused, reported as a red flag with what code found | `tests/test_triage.py::test_unreadable_document_is_reported_as_a_red_flag_not_dropped` |
| The page to on-call cannot be delivered | retried, then the incident ends as **failed** with `page_failed` (never reported as escalated) | `tests/test_reliability.py::test_escalation_that_cannot_be_delivered_fails_loudly` |
| Internal bug | fails closed and pages a human | [docs/NEAR_MISS_LOG.md](docs/NEAR_MISS_LOG.md) #2 |

## Known limits

See [THREAT_MODEL.md § What we do not defend against](THREAT_MODEL.md#what-we-do-not-defend-against-honest-limits).
