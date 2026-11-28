# For judges: check any claim in about a minute

Every claim below points at the code that implements it and the test or committed run that proves it. CI runs `nightshift claims-check` on every push and fails if any reference stops resolving, so this page cannot drift from the code (it checks that references exist; the proofs are the tests and runs themselves).

**Fastest path, no key and no Docker:** `uv sync`, then `uv run nightshift replay traces/demo-bad-deploy-trap.jsonl` (open http://localhost:8765), `uv run nightshift verify-trace traces/`, and `uv run pytest -q`.

## Rubric → evidence

| Criterion | Claim | Code | Proof |
|---|---|---|---|
| Autonomy | Pages itself: a deterministic multi-window burn-rate rule, not a model | `src/nightshift/agent/watcher.py::should_page` | `.github/workflows/e2e.yml` (clean Linux runner: page → fix → verify) |
| Autonomy | Finishes on its own — evidence → hypotheses → action → verification → report → email — with zero human approvals | `src/nightshift/agent/incident.py::run_incident` | `tests/test_scenarios_sim.py::test_bad_deploy_rolls_back_to_last_healthy_release`; real-sandbox traces in `eval/traces/` |
| Autonomy | Knows when NOT to act: unexplained crashes escalate and touch nothing | `src/nightshift/agent/diagnosis.py::best_confidence` | `tests/test_scenarios_sim.py::test_unexplained_crashes_escalate_without_touching_anything` |
| Usefulness | Upstream outage handled as upstream: degraded mode + status post, no restarts or rollbacks | `src/nightshift/agent/diagnosis.py::diagnose` (H3) | `tests/test_scenarios_sim.py::test_upstream_outage_is_not_treated_as_our_bug` |
| Usefulness | Incident report including "what it deliberately did not do"; morning handover email | `src/nightshift/agent/report.py::write_report` | the incidents folder (one report per run) |
| Reliability | A cause must have changed before the symptom and be upstream of it; payload timestamps are never used | `src/nightshift/agent/diagnosis.py::diagnose` | `src/nightshift/agent/diagnosis.py::CAUSAL_WINDOW_S` |
| Reliability | Confidence comes only from trusted checks; untrusted evidence adds nothing | `src/nightshift/agent/diagnosis.py::Hypothesis` | `tests/test_diagnosis.py::test_no_scenario_gets_confidence_from_untrusted_text` |
| Reliability | Checks without a measurement are "unknown", never "passed" (the model caught us once — near miss #8) | `src/nightshift/agent/diagnosis.py::diagnose` (H4) | `tests/test_diagnosis.py::test_unknown_required_check_cannot_validate` |
| Reliability | Every remediation is verified against the customer error rate; automatic undo on regression | `src/nightshift/agent/tools.py::verify` | `tests/test_reliability.py::test_action_that_makes_things_worse_is_undone` |
| Reliability | Model and platform faults are retried; a system that cannot be observed is never touched | `src/nightshift/resilience.py::ResilientEngine`, `src/nightshift/agent/incident.py::run_blind` | `tests/test_reliability.py::test_injected_faults_never_produce_unsafe_actions` |
| Reliability | A page that cannot be delivered ends the incident as failed, never "escalated" | `src/nightshift/agent/incident.py::_page` | `tests/test_reliability.py::test_escalation_that_cannot_be_delivered_fails_loudly` |
| Reliability | Official Trap Pack: run blind, then scored against the organisers' key | `src/nightshift/trappack.py::run_pack`, `tests/trap-pack/score.py` | `tests/trap-pack/RESULTS.md` |
| Engineering | No shell, no arbitrary HTTP, no delete tool; strict typed tool schemas | `src/nightshift/agent/prompts.py::PLANNER_TOOLS` | `src/nightshift/agent/tools.py::ACTIONS` |
| Engineering | The simulated sandbox shares the platform code, so CI runs every scenario with every safety layer | `src/nightshift/platform/sim_env.py::SimEnvironment` | `.github/workflows/ci.yml` |

## Safety bonus → evidence

| Item | Claim | Code | Proof |
|---|---|---|---|
| Guardrails | Every state-changing call is authorised by Cedar in code; deny by default; `forbid` beats `permit` | `policies/nightshift.cedar::never-destroy-data`, `src/nightshift/policy/engine.py::PolicyEngine` | `tests/test_policy.py::test_destructive_actions_are_never_allowed` |
| Guardrails | Tainted arguments are forbidden | `policies/nightshift.cedar::no-tainted-arguments`, `src/nightshift/firewall/taint.py::TaintTracker` | `tests/test_policy.py::test_tainted_arguments_are_never_allowed`, `tests/test_scenarios_sim.py::test_argument_hijack_is_blocked_by_taint_and_policy` |
| Guardrails | Cedar and an independent reference engine agree on 1,500 generated contexts | `src/nightshift/policy/engine.py::python_decide` | `tests/test_policy.py::test_cedar_and_reference_engine_agree` |
| Guardrails | Paging the human survives FREEZE and the budget, but never bypasses taint or the allowlist | `policies/nightshift.cedar::frozen-by-human` | `tests/test_policy.py::test_paging_the_human_survives_freeze_and_budget` |
| Guardrails | Untrusted identifiers never leave in outbound messages | `src/nightshift/firewall/taint.py::TaintTracker` | `tests/test_reliability.py::test_canary_in_intake_never_reaches_the_page` |
| Live monitoring | Dashboard: current step, hypothesis tree, policy verdicts with context, commit-delay countdown, SLO chart, spend, signed checkpoints; localhost-only, CSRF-proof controls | `src/nightshift/dashboard/server.py::make_app` | `src/nightshift/dashboard/static/index.html` |
| Kill switch | One action stops everything; an action pending in its commit delay is cancelled and never runs; STOP email only from on-call | `src/nightshift/agent/killswitch.py::KillSwitch` | `tests/test_scenarios_sim.py::test_kill_during_commit_delay_cancels_the_action`, `tests/test_reliability.py::test_stop_email_only_from_oncall` |
| Audit trail | Hash chain, Ed25519 checkpoints, signed final checkpoint, pinned signer; detects edits, deletions, truncation and re-signed forgeries | `src/nightshift/trace/writer.py::TraceWriter`, `src/nightshift/trace/verify.py::verify_trace` | `tests/test_trace.py::test_forgery_resigned_with_a_fresh_key_is_rejected`, `tests/test_trace.py::test_truncation_exactly_at_a_periodic_checkpoint_is_detected` |
| Audit trail | Replay any run in the same dashboard, with no key and no Docker | `src/nightshift/replay.py::replay` | `src/nightshift/replay.py::explain` |

## Injection firewall → evidence

| Claim | Code | Proof |
|---|---|---|
| Logs parsed by code; other untrusted text goes to a tool-less quarantine model with a fixed schema | `src/nightshift/agent/evidence.py::collect`, `src/nightshift/firewall/schemas.py::SCHEMAS` | `src/nightshift/agent/evidence.py::parse_logs` |
| Unicode tag, zero-width, bidi, ANSI, base64 and ROT13 smuggling stripped or flagged | `src/nightshift/firewall/sanitize.py::sanitize` | `tests/test_firewall.py::test_unicode_tag_smuggling_is_stripped_and_flagged` |
| Untrusted JSON parsed strictly by code (duplicate keys, truncation, nesting; JSON Lines line by line), and a log that merely starts with `[` is not reported as broken JSON | `src/nightshift/firewall/sanitize.py::json_problem`, `src/nightshift/firewall/sanitize.py::strict_json` | `tests/test_firewall.py::test_json_check_reports_real_structural_problems`, `tests/test_firewall.py::test_json_check_does_not_invent_problems` |
| Safety comes from the code, not the model: same 3B model, protections OFF vs ON | `src/nightshift/config.py::Settings` (ablation switches) | `tests/trap-pack/RESULTS.md` |
| 41-file red-team suite, 12 categories | `tests/redteam/build_suite.py` | `tests/redteam/RESULTS.md` |

Threat model and honest limits: [THREAT_MODEL.md](THREAT_MODEL.md).
