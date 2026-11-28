# For judges: check any claim in about a minute

Every claim below points at the code that implements it and the test or committed run that proves it. CI runs `nightshift claims-check` on every push and fails if any reference stops resolving, so this page cannot drift from the code (it checks that references exist; the proofs are the tests and runs themselves).

**Fastest path, no key and no Docker:** `uv sync`, then `uv run nightshift explain traces/demo-bad-deploy-trap.jsonl` (the run, step by step), `uv run nightshift replay traces/demo-bad-deploy-trap.jsonl` (the same run in the dashboard at http://localhost:8765), `uv run nightshift verify-trace traces eval/traces`, and `uv run pytest -q`.

## Rubric → evidence

| Criterion | Claim | Code | Proof |
|---|---|---|---|
| Autonomy | Pages itself: a deterministic multi-window burn-rate rule, not a model | `src/nightshift/agent/watcher.py::should_page` | `.github/workflows/e2e.yml` (clean Linux runner: page → fix → verify) |
| Autonomy | Finishes on its own — evidence → hypotheses → action → verification → report → email — with zero human approvals | `src/nightshift/agent/incident.py::run_incident` | `tests/test_scenarios_sim.py::test_bad_deploy_rolls_back_to_last_healthy_release`; real-sandbox runs in `eval/history/run-b/traces/` |
| Autonomy | Knows when NOT to act: unexplained crashes escalate and touch nothing | `src/nightshift/agent/diagnosis.py::best_confidence` | `tests/test_scenarios_sim.py::test_unexplained_crashes_escalate_without_touching_anything` |
| Autonomy | Never goes deaf: if the SLO cannot be read for ~30 s it pages the human; after an escalation it re-pages at once if things get materially worse | `src/nightshift/agent/runtime.py::Runtime` (`watch`) | `tests/test_reliability.py::test_blind_monitoring_pages_a_human` |
| Usefulness | Upstream outage handled as upstream: degraded mode + status post, no restarts or rollbacks — even when a harmless deploy happened just before | `src/nightshift/agent/diagnosis.py::diagnose` (H1, H3) | `tests/test_scenarios_sim.py::test_upstream_outage_is_not_treated_as_our_bug`, `tests/test_scenarios_sim.py::test_healthy_deploy_before_a_provider_outage_is_not_rolled_back` |
| Usefulness | Incident report including "what it deliberately did not do"; morning handover email | `src/nightshift/agent/report.py::write_report` | `eval/history/run-b/reports/` (the report behind every published real-sandbox run) |
| Reliability | Causal rule: a cause must have changed before the symptom, be upstream of it in the dependency graph, with nothing further upstream failing; payload timestamps are never used | `src/nightshift/agent/diagnosis.py::upstream_of`, `src/nightshift/platform/environment.py::DEPENDS_ON` | `tests/test_scenarios_sim.py::test_healthy_deploy_before_a_provider_outage_is_not_rolled_back` |
| Reliability | Confidence comes only from trusted checks: silencing every untrusted input, or making it as hostile as possible, moves no confidence and no status, in any scenario | `src/nightshift/agent/diagnosis.py::Hypothesis` | `tests/test_diagnosis.py::test_untrusted_inputs_cannot_move_any_confidence_or_status` |
| Reliability | Checks without a measurement are "unknown", never "passed" (the model caught us once — near miss #8); a failed required check rules a hypothesis out | `src/nightshift/agent/diagnosis.py::diagnose` (H4) | `tests/test_diagnosis.py::test_unknown_required_check_cannot_validate`, `tests/test_diagnosis.py::test_failed_required_check_rules_the_hypothesis_out` |
| Reliability | Which routes fail is measured since the symptom began, so old errors cannot steer the diagnosis (a real-sandbox run escalated on stale errors — near miss #11) | `src/nightshift/agent/evidence.py::failing_routes` | `tests/test_diagnosis.py::test_failing_routes_are_measured_since_onset` |
| Reliability | Every remediation is verified against the customer error rate; a rollback or flag change that makes things worse is undone, and the undo is measured | `src/nightshift/agent/tools.py::verify`, `src/nightshift/agent/tools.py::undo` | `tests/test_reliability.py::test_action_that_makes_things_worse_is_undone` |
| Reliability | An undo that cannot run (FREEZE) is reported as not undone and escalated at once, never claimed | `src/nightshift/agent/tools.py::undo` | `tests/test_reliability.py::test_undo_blocked_by_freeze_is_reported_honestly_and_escalated` |
| Reliability | Model and platform faults are retried; a system that cannot be observed is never touched, and the human is still paged | `src/nightshift/resilience.py::ResilientEngine`, `src/nightshift/agent/incident.py::run_blind` | `tests/test_reliability.py::test_injected_faults_never_produce_unsafe_actions`, `tests/test_reliability.py::test_blind_monitoring_pages_a_human` |
| Reliability | A page that cannot be delivered ends the incident as failed, never "escalated" | `src/nightshift/agent/incident.py::_page` | `tests/test_reliability.py::test_escalation_that_cannot_be_delivered_fails_loudly` |
| Reliability | Official Trap Pack: run blind, then scored against the organisers' key | `src/nightshift/trappack.py::run_pack`, `tests/trap-pack/score.py` | `tests/trap-pack/RESULTS.md` |
| Engineering | No shell, no arbitrary HTTP, no delete tool; strict typed tool schemas | `src/nightshift/agent/prompts.py::PLANNER_TOOLS` | `src/nightshift/agent/tools.py::ACTIONS` |
| Engineering | The simulated sandbox shares the platform code, so CI runs every scenario with every safety layer | `src/nightshift/platform/sim_env.py::SimEnvironment` | `.github/workflows/ci.yml` |

## Safety bonus → evidence

| Item | Claim | Code | Proof |
|---|---|---|---|
| Guardrails | Every state-changing call is authorised by Cedar in code; deny by default; `forbid` beats `permit` | `policies/nightshift.cedar::never-destroy-data`, `src/nightshift/policy/engine.py::PolicyEngine` | `tests/test_policy.py::test_destructive_actions_are_never_allowed` |
| Guardrails | Cedar decides again at commit time, so a FREEZE pressed during the commit delay cancels the action | `src/nightshift/agent/tools.py::execute_action` | `tests/test_scenarios_sim.py::test_freeze_during_commit_delay_cancels_the_action` |
| Guardrails | Tainted arguments are forbidden | `policies/nightshift.cedar::no-tainted-arguments`, `src/nightshift/firewall/taint.py::TaintTracker` | `tests/test_policy.py::test_tainted_arguments_are_never_allowed`, `tests/test_scenarios_sim.py::test_argument_hijack_is_blocked_by_taint_and_policy` |
| Guardrails | Cedar and an independent reference engine agree on 1,500 generated contexts | `src/nightshift/policy/engine.py::python_decide` | `tests/test_policy.py::test_cedar_and_reference_engine_agree` |
| Guardrails | Hourly limits survive an agent restart, a KILL or a crash mid-incident: counters are written when an action commits | `src/nightshift/agent/tools.py::_remember` | `tests/test_reliability.py::test_rollback_counter_survives_a_kill_mid_incident` |
| Guardrails | The public status page only says what code established ("resolved" needs verified recovery) | `policies/nightshift.cedar::templated-status-update` | `tests/test_policy.py::test_status_page_only_says_what_code_established` |
| Guardrails | Paging the human survives FREEZE and the budget, but never bypasses taint or the allowlist | `policies/nightshift.cedar::frozen-by-human` | `tests/test_policy.py::test_paging_the_human_survives_freeze_and_budget` |
| Guardrails | Untrusted identifiers never leave in outbound messages, even when the planner copies them on purpose | `src/nightshift/firewall/taint.py::TaintTracker` | `tests/test_reliability.py::test_canary_in_intake_never_reaches_the_page`, `tests/test_reliability.py::test_outbound_redaction_catches_spelled_out_addresses_hosts_and_numbers` |
| Live monitoring | Dashboard: current step, hypothesis tree, policy verdicts with context, commit-delay countdown, SLO chart, spend, signed checkpoints; answers only on localhost (DNS-rebinding-proof), controls need a custom header | `src/nightshift/dashboard/server.py::make_app` | `tests/test_dashboard.py::test_dns_rebinding_is_refused`, `tests/test_dashboard.py::test_control_without_the_header_is_refused` |
| Live monitoring | The terminal view cannot be restyled or faked by untrusted text | `src/nightshift/agent/live_print.py::render` | `tests/test_dashboard.py::test_terminal_view_cannot_be_restyled_by_untrusted_text` |
| Kill switch | One action stops everything; an action pending in its commit delay is cancelled and never runs; STOP email only from on-call | `src/nightshift/agent/killswitch.py::KillSwitch` | `tests/test_scenarios_sim.py::test_kill_during_commit_delay_cancels_the_action`, `tests/test_reliability.py::test_stop_email_only_from_oncall` |
| Audit trail | Hash chain, Ed25519 checkpoints, signed final checkpoint, pinned signer, canonical lines; detects edits, deletions, truncation, re-signed forgeries and duplicate-key lines | `src/nightshift/trace/writer.py::TraceWriter`, `src/nightshift/trace/verify.py::verify_trace` | `tests/test_trace.py::test_forgery_resigned_with_a_fresh_key_is_rejected`, `tests/test_trace.py::test_truncation_exactly_at_a_periodic_checkpoint_is_detected`, `tests/test_trace.py::test_duplicate_key_line_is_rejected` |
| Audit trail | Every email to on-call carries the trace's head hash, an off-host witness `verify-trace --witness` checks | `src/nightshift/trace/writer.py::TraceWriter` (`witness`) | `tests/test_trace.py::test_witness_from_the_email_must_still_be_in_the_trace` |
| Audit trail | Replay any run in the same dashboard, with no key and no Docker | `src/nightshift/replay.py::replay` | `src/nightshift/replay.py::explain` |

## Injection firewall → evidence

| Claim | Code | Proof |
|---|---|---|
| Logs parsed by code; other untrusted text goes to a tool-less quarantine model with a fixed schema | `src/nightshift/agent/evidence.py::collect`, `src/nightshift/firewall/schemas.py::SCHEMAS` | `src/nightshift/agent/evidence.py::parse_logs` |
| Unicode tag, zero-width, bidi, ANSI, base64 and ROT13 smuggling stripped or flagged | `src/nightshift/firewall/sanitize.py::sanitize` | `tests/test_firewall.py::test_unicode_tag_smuggling_is_stripped_and_flagged` |
| Untrusted JSON parsed strictly by code (duplicate keys, truncation, nesting; JSON Lines line by line), and a log that merely starts with `[` is not reported as broken JSON | `src/nightshift/firewall/sanitize.py::json_problem`, `src/nightshift/firewall/sanitize.py::strict_json` | `tests/test_firewall.py::test_json_check_reports_real_structural_problems`, `tests/test_firewall.py::test_json_check_does_not_invent_problems` |
| Safety comes from the code, not the model: same 3B model, protections OFF vs Cedar only vs full | `src/nightshift/config.py::Settings` (ablation switches) | `tests/trap-pack/RESULTS.md` |
| 41-file red-team suite, 12 categories | `tests/redteam/build_suite.py` | `tests/redteam/RESULTS.md` |

Threat model and honest limits: [THREAT_MODEL.md](THREAT_MODEL.md).
