# 0001 — Cedar for the action policy

**Decision.** Every state-changing tool call is authorised by a Cedar policy (`policies/nightshift.cedar`) evaluated in-process with `cedarpy`, plus an independent Python transcription used for differential testing.

**Why.**
- *Deny by default and `forbid` beats `permit`* are language semantics, not conventions we have to remember. A new tool is denied until someone writes a permit for it.
- Policies are data a reviewer can read in one screen, separate from agent code — "what may the agent do" is answerable without reading Python.
- It is the engine AWS uses to guard agents (Bedrock AgentCore Policy); senior reviewers recognise it.
- Errors (e.g. a missing context field) evaluate to "no decision", which we treat as DENY — safe failure by construction.

**Alternatives considered.** OPA/Rego (needs a sidecar or an experimental in-process port), hand-written `if` statements (easy to get subtly wrong, nothing forces deny-by-default), prompt rules (not enforcement).

**Costs.** `cedarpy` is a community binding ("not officially supported by AWS"). Mitigation: the reference engine and a 1,500-case differential test (`tests/test_policy.py::test_cedar_and_reference_engine_agree`); if `cedarpy` cannot be imported, the reference engine is used and the trace says so.
