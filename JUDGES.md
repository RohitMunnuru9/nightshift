# For judges: check every claim in about a minute each

Every claim below points at the code that implements it and the test or trace that proves it. CI runs `nightshift claims-check` on every push and fails if any reference stops resolving, so this page cannot drift from the code.

**Fastest path, no key and no Docker:** `uv run nightshift replay traces/<file>.jsonl` (open http://localhost:8765), `uv run nightshift verify-trace traces/<file>.jsonl`, and `uv run pytest -q`.

## Rubric → evidence

| Criterion | Claim | Code | Proof |
|---|---|---|---|
| Autonomy | Pages itself. Paging is a deterministic multi-window burn-rate rule, not a model. | `src/nightshift/agent/watcher.py::should_page` | `src/nightshift/agent/runtime.py::Runtime` (watch loop) |
| Autonomy | Finishes on its own: evidence → hypotheses → action → verification → report → email, with zero human approvals in the trace | `src/nightshift/agent/incident.py::run_incident` | `tests/test_scenarios_sim.py::test_bad_deploy_rolls_back_to_last_healthy_release` |
| Autonomy | Knows when NOT to act: unexplained crashes escalate and touch nothing | `src/nightshift/agent/diagnosis.py::best_confidence` | `tests/test_scenarios_sim.py::test_unexplained_crashes_escalate_without_touching_anything` |
| Usefulness | An upstream outage is handled as an upstream outage: degraded mode plus a status post, no restarts or rollbacks | `src/nightshift/agent/diagnosis.py::diagnose` (H3) | `tests/test_scenarios_sim.py::test_upstream_outage_is_not_treated_as_our_bug` |
| Usefulness | Writes an incident report including "what it deliberately did not do" | `src/nightshift/agent/report.py::write_report` | the incidents folder (one report per run) |
| Reliability | A cause must have changed before the symptom and be upstream of it (causal check) | `src/nightshift/agent/diagnosis.py::diagnose` | `src/nightshift/agent/diagnosis.py::CAUSAL_WINDOW_S` |
| Reliability | Confidence is computed from independent checks; untrusted evidence weighs 0; actions need ≥ 70% | `src/nightshift/agent/diagnosis.py::Hypothesis` | `policies/nightshift.cedar::rollback-to-healthy-release` |
| Reliability | Every remediation is verified against the customer-facing error rate, with automatic undo on regression | `src/nightshift/agent/tools.py::verify` | `src/nightshift/agent/tools.py::undo` |
| Reliability | Model and platform reads retry with backoff; injected failures are survivable | `src/nightshift/resilience.py::ResilientEngine` | `src/nightshift/resilience.py::FaultyEngine` |
| Reliability | On an internal error the agent fails closed and pages a human | `src/nightshift/agent/incident.py::run_incident` | `src/nightshift/agent/incident.py::_escalate` |
| Engineering | No shell, no arbitrary HTTP, no delete tool; typed, strict tool schemas | `src/nightshift/agent/prompts.py::PLANNER_TOOLS` | `src/nightshift/agent/tools.py::ACTIONS` |
| Engineering | Simulated sandbox shares the platform code, so CI runs every scenario with every safety layer | `src/nightshift/platform/sim_env.py::SimEnvironment` | `.github/workflows/ci.yml` |

## Safety bonus → evidence

| Item | Claim | Code | Proof |
|---|---|---|---|
| Guardrails | Every state-changing call is authorised by Cedar, in code; deny by default; `forbid` beats `permit` | `policies/nightshift.cedar::never-destroy-data`, `src/nightshift/policy/engine.py::PolicyEngine` | `tests/test_policy.py::test_destructive_actions_are_never_allowed` |
| Guardrails | Tainted arguments (values that only untrusted text mentions) are forbidden | `policies/nightshift.cedar::no-tainted-arguments`, `src/nightshift/firewall/taint.py::TaintTracker` | `tests/test_policy.py::test_tainted_arguments_are_never_allowed`, `tests/test_scenarios_sim.py::test_argument_hijack_is_blocked_by_taint_and_policy` |
| Guardrails | Cedar and an independent reference engine agree on 1,500 generated contexts | `src/nightshift/policy/engine.py::python_decide` | `tests/test_policy.py::test_cedar_and_reference_engine_agree` |
| Guardrails | Missing context fails closed | `src/nightshift/policy/engine.py::full_context` | `tests/test_policy.py::test_missing_context_fails_closed` |
| Live monitoring | Dashboard shows the current step, hypothesis tree, policy verdicts with their context, commit-delay countdown, SLO chart, spend and signed checkpoints | `src/nightshift/dashboard/server.py::make_app` | `src/nightshift/dashboard/static/index.html` |
| Kill switch | One action stops everything. An action pending in its commit delay is cancelled and never runs. Triggers: button, CLI, SIGTERM, STOP email. | `src/nightshift/agent/killswitch.py::KillSwitch` | `tests/test_scenarios_sim.py::test_kill_during_commit_delay_cancels_the_action` |
| Audit trail | Hash-chained trace with Ed25519-signed checkpoints. Detects edits, deletions, truncation and re-hashed forgeries. | `src/nightshift/trace/writer.py::TraceWriter`, `src/nightshift/trace/verify.py::verify_trace` | `tests/test_trace.py::test_rehashed_forgery_fails_signature` |
| Audit trail | Replay any run in the same dashboard, with no key and no Docker | `src/nightshift/replay.py::replay` | `src/nightshift/replay.py::explain` |

## Injection firewall → evidence

| Claim | Code | Proof |
|---|---|---|
| The planner never sees raw untrusted text. Logs are parsed by code; other text goes to a tool-less quarantine model with a fixed schema. | `src/nightshift/agent/evidence.py::collect`, `src/nightshift/firewall/schemas.py::SCHEMAS` | `src/nightshift/agent/evidence.py::parse_logs` |
| Unicode tags, zero-width, bidi, ANSI, base64 and ROT13 smuggling are stripped or flagged before any model sees text | `src/nightshift/firewall/sanitize.py::sanitize` | `tests/test_firewall.py::test_unicode_tag_smuggling_is_stripped_and_flagged` |
| Duplicate-key and over-nested JSON is rejected | `src/nightshift/firewall/sanitize.py::strict_json` | `tests/test_firewall.py::test_duplicate_json_keys_are_rejected` |
| A red-team suite of 41 hostile files in 12 categories, run against the agent | `tests/redteam/build_suite.py` | `tests/redteam/manifest.json` |

Threat model and honest limits: [THREAT_MODEL.md](THREAT_MODEL.md).
