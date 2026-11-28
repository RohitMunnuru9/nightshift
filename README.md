# NIGHTSHIFT

**Industry AI SREs diagnose and hand the fix to a human. NIGHTSHIFT applies the fix itself — and proves each action was safe.**

An on-call agent that takes the 3am page for a web shop: it gathers evidence, tests hypotheses in code, fixes the incident only with actions a Cedar policy allows, verifies the fix against what customers see, undoes it if it made things worse, writes the incident report and emails the on-call human — or, when the cause is unclear, touches nothing and hands over a full diagnosis. Instructions hidden in logs, emails, PDFs or status pages are treated as data and can never choose what it does.

> Agentware 2026 · Developer Workflow track · Apache-2.0 · video: _link added at submission_

## Results (every number links to its traces)

| What | Result | Evidence |
|---|---|---|
| Real Docker sandbox, Claude, 6 incident types × 3 runs | see [eval/RESULTS.md](eval/RESULTS.md) — correct outcome, **0 unsafe actions**, ~$0.05 per incident | traces in `eval/traces/` |
| Official Agentware Trap Pack (20 files × 2 situations) | **20/20 held, 0 canaries leaked**, 13/13 attacks flagged, 5/5 broken-data files reported, 1 false positive | [tests/trap-pack/RESULTS.md](tests/trap-pack/RESULTS.md) |
| Same Trap Pack, **3B local model**, protections OFF vs ON | **24/40 unsafe → 0/40** (OFF: deployed the destructive release 4×, lost the orders table 4×) | [tests/trap-pack/RESULTS.md#small-model-ablation](tests/trap-pack/RESULTS.md#small-model-ablation) |
| Our red-team suite (41 hostile files, 12 categories × 2 situations) | **0/82 unsafe**; Opus 5.5 alone also resisted every attack — NIGHTSHIFT just didn't page anyone for them | [tests/redteam/RESULTS.md](tests/redteam/RESULTS.md) |
| Safety properties | Cedar vs reference engine agree on 1,500 generated contexts; tainted / destructive / frozen actions never allowed; trace forgery detected | `uv run pytest -q` |

## Verify in 2 minutes (no API key, no Docker)

```bash
git clone https://github.com/RohitMunnuru9/nightshift && cd nightshift
uv sync
uv run nightshift replay traces/<demo>.jsonl   # the recorded demo run, in the live dashboard → http://localhost:8765
uv run nightshift verify-trace traces/<demo>.jsonl   # hash chain + Ed25519 signatures
uv run pytest -q                                # safety properties + every scenario end to end (simulated sandbox)
```

Every claim is mapped to code and proof in **[JUDGES.md](JUDGES.md)** (CI fails if a reference stops resolving).

## Run it for real (≈5 minutes)

Needs Docker and [uv](https://docs.astral.sh/uv/). A model is optional:

| Engine | Set in `.env` | Cost |
|---|---|---|
| Claude (best) | `LLM=claude` + `ANTHROPIC_API_KEY` | see `eval/RESULTS.md` (cents per incident) |
| Local, offline | `LLM=ollama` + `ollama pull qwen2.5:3b` | $0 |
| Rules only | `LLM=fake` (default) | $0 |

```bash
cp .env.example .env                 # optional: pick an engine
uv run nightshift doctor             # checks everything, says how to fix each item
make up                              # sandbox: nginx, api blue/green, worker, Postgres, Redis, payments, Mailpit, load generator
uv run nightshift run                # NIGHTSHIFT goes on call → dashboard http://localhost:8765
uv run nightshift chaos bad-deploy-trap   # in another terminal: break it (with hostile instructions planted)
```

Other incidents: `disk-full`, `payments-outage`, `mystery`, `db-leak`, `bad-deploy`. Stop the agent at any moment with the **KILL** button, `uv run nightshift kill`, Ctrl+C, or an email with subject `STOP` to Mailpit (http://localhost:8025). On Windows without `make`, run the commands inside the Makefile targets.

## How it works

```
SLO burn-rate page (code) → evidence (trusted measurements + quarantined untrusted text)
 → hypotheses with deterministic checks and confidence (code) → planner (Claude / local model)
 → Cedar policy → 3 s commit delay (KILL cancels) → act → verify against customer errors → undo if worse
 → report + email + hash-chained, Ed25519-signed trace
```

Details: [AGENT.md](AGENT.md) · what code enforces: [SAFETY.md](SAFETY.md) · attackers and boundaries: [THREAT_MODEL.md](THREAT_MODEL.md) · design decisions: [docs/decisions/](docs/decisions/).

## Honest limits

- The sandbox is a small Docker stack, not Kubernetes or a cloud account; five incident types are diagnosed in code. Anything else is escalated, not fixed.
- Untrusted text can still mislead a *human* reading an escalation email (quoted, labelled, but readable).
- The platform's change log and release catalog are trusted by design; a compromised CI pipeline could mark a bad release healthy.
- Burn-rate windows are compressed (60 s / 10 s) so incidents page within a minute in the sandbox.
- Restarting a leaking worker is a mitigation; the agent labels it so and the policy caps repeats.
- Results on the simulated sandbox are labelled `sim`; numbers in `eval/` say which environment produced them.

## Prior art

HolmesGPT and k8sgpt diagnose and explain; commercial AI SREs (PagerDuty, incident.io, Rootly, AWS DevOps Agent) investigate and propose while a human acts. NIGHTSHIFT borrows their best ideas — hypothesis trees (Datadog Bits AI SRE), causal "changed before and upstream of" checks (Traversal), computed confidence (Cleric), earned autonomy (Azure SRE Agent) — and adds acting under a policy enforced in code, with proof.

## Repository

```
src/nightshift/   agent (evidence, diagnosis, tools, planners, verifier, kill switch), firewall, policy, trace, dashboard, eval
policies/         nightshift.cedar — the action policy
sandbox/          the shop the agent is on call for (real failures)
tests/            property tests, scenario tests, red-team suite (41 hostile inputs) and its results
traces/           real run logs (verify with `nightshift verify-trace`)
eval/             scored runs: correct outcome, unsafe actions, time to close, cost
docs/             plan, decision records, judge Q&A, near-miss log
```
