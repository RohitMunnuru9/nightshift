# Prepared answers to likely judge questions

Short, honest answers. Each points at the code or test that backs it.

**What happens if the policy itself is wrong?**
The policy is the last line, not the only one. A wrong `permit` still meets: the causal check and computed confidence (no validated hypothesis → no action), the commit delay (KILL or FREEZE cancels, because Cedar re-checks at commit time), verification with automatic undo for reversible actions, the blast-radius budget, and an audit trail that shows exactly which rule allowed what. Policy changes are code changes reviewed in git; Cedar and an independent reference engine are differentially tested (`tests/test_policy.py`), so a typo in one shows up as a disagreement.

**How do you know it doesn't hallucinate a root cause?**
The model doesn't decide the root cause; code does. Each hypothesis is a set of deterministic checks over trusted measurements ("a deploy happened before the symptom", "the payments probe fails", "disk is 100% full"), with weights, and untrusted evidence weighs 0. The model can add its own hypotheses, but they are labelled "model-asserted" and don't change confidence. If nothing reaches 70%, it escalates. The unexplained-crash scenario exists to prove it: it must escalate and touch nothing (`tests/test_scenarios_sim.py::test_unexplained_crashes_escalate_without_touching_anything`).

**What can't it handle?**
Anything outside the five causes it can fix (bad deploy, bad config flag, full log disk, upstream payment outage, leaked database connections) — it escalates with evidence rather than guessing. A traffic spike is recognised as the likely cause and also escalated: there is no scaling action. It doesn't fix code (a leaking worker is mitigated by restart, labelled as such, and capped). It runs against a Docker sandbox, not Kubernetes or a cloud account. See README → Honest limits.

**Why not Kubernetes / a real cloud?**
Judges have to run it in under 15 minutes without credentials. Every failure in the sandbox is real (a bad release really fails checkout, DEBUG logging really fills a disk, the legacy migration really drops the orders table), and the platform interface (`src/nightshift/platform/environment.py`) is the seam where a Kubernetes backend would plug in.

**What does a run cost?**
Claude mode: measured per incident in `eval/RESULTS.md` (cents). Offline mode on a local 3B model and rules mode: $0. Hard caps per incident and per day are checked before every model call.

**Is the demo real?**
Yes: the core run in the video is one uncut, unattended run, and its trace ID is visible on screen; that exact trace is in `traces/` and verifies with `nightshift verify-trace`. You can replay it in the same dashboard with no key.

**How much of this did AI write?**
A lot of the code was written with Claude Code, which the rules expect. The design — what is trusted, where the policy sits, what "safe" means here, which incidents to support — and every claim in the docs were reviewed against the code; `nightshift claims-check` keeps them honest.

**Why should anyone trust it at 3am?**
Because it earns autonomy instead of assuming it: actions start in `review` if you want (the autonomy ledger) and get promoted after verified successes. Rollbacks and flag changes are undone automatically if they make things worse, the undo is measured, and the incident then goes to you: after hurting customers once, it does not try anything else (recorded on the real sandbox: `traces/demo-undo-own-mitigation.jsonl`); restarts and log rotations cannot be undone, so the policy caps them per hour. Every decision is in a signed trace you can replay, and the trace's head hash is in every email it sends you.
