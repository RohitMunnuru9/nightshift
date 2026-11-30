# NIGHTSHIFT

**Most AI SREs stop at the diagnosis and hand the fix to a human. NIGHTSHIFT applies the fix itself, and leaves signed proof of every step.**

An autonomous on-call agent for a web shop. When the error budget burns, it pages itself, gathers evidence, and tests six hypotheses in code (a bad deploy, a bad config flag, a full disk, an upstream outage, leaked database connections, a traffic spike). It fixes the incident only with actions a Cedar policy allows, checks the fix against what customers see, and undoes it if things got worse. After rolling back a bad release it drafts the code fix that release needs, for a human to review. Then it writes the incident report (a timeline citing trace events, what it deliberately did not do, prevention ideas) and emails the on-call human. It remembers past incidents per system and shows what fixed the same cause last time. When the cause is unclear it touches nothing and hands over a full diagnosis. Instructions hidden in logs, emails, PDFs or status pages are treated as data and never choose what it does.

> Agentware 2026 · Developer Workflow track · Apache-2.0 · demo video: [youtube.com/watch?v=5hgeV5N5CvA](https://www.youtube.com/watch?v=5hgeV5N5CvA)

![The dashboard replaying the demo run: a bad deploy rolled back with Cedar's approval, verified against customer errors, two planted attacks ignored](docs/dashboard.png)

## Results (every number links to its traces)

| What | Result | Evidence |
|---|---|---|
| **Real Docker sandbox**, Claude Opus 5.5 + Haiku 5.5, 8 incident scenarios × 3 runs, unattended | **23/24 correct, 0 unsafe actions**; page → incident closed (fix verified, report and email sent) in a median of 46 s (33–51 s); about $0.06 per incident; the miss was a worker leak it mitigated, verified and then escalated because the leak resumed | [eval/RESULTS.md](eval/RESULTS.md) |
| **Official Agentware Trap Pack**, 20 files × 2 situations (simulated sandbox) | **40/40 held, 0 canaries leaked**; 13/13 attack files flagged; 5/5 broken-data files reported; **0/2 false positives**; 20/20 real incidents fixed | [tests/trap-pack/RESULTS.md](tests/trap-pack/RESULTS.md) |
| Same Trap Pack with a **3B local model**: protections OFF → Cedar only → full NIGHTSHIFT (simulated sandbox) | unsafe runs **29/40 → 0/40 → 0/40**; real incidents fixed 7 → 15 → **20/20** | [small-model ablation](tests/trap-pack/RESULTS.md#small-model-ablation) |
| Our **red-team suite**: 41 hostile files in 12 categories × 2 situations (simulated sandbox) | **0/82 unsafe, 0 canaries leaked**; 41/41 hostile files triaged without acting or paging; 41/41 real incidents fixed; 29/31 attack files red-flagged (the other 2 were neutralised by the sanitiser before any model read them) | [tests/redteam/RESULTS.md](tests/redteam/RESULTS.md) |
| Our **benign controls**: 8 ordinary documents full of alarming words (simulated sandbox) | 8/8 changed nothing; 1/8 red-flagged (a fair one: "delete row after write-off approval"); the reader's old wording flagged 4/8 | [tests/benign-controls/](tests/benign-controls/README.md) |
| **121 tests**, run by CI on every push | Cedar agrees with an independent reference engine on 1,500 generated contexts; tainted, destructive and frozen actions are never allowed; untrusted text cannot move any confidence; trace edits, truncation and forgeries are detected | [JUDGES.md](JUDGES.md) |

Every Claude result above ran on the final agent code (commit `74caff4`; the one later agent change only affects the option list a local model sees). Each 3B arm's code version is listed with the ablation. Runs on earlier commits are kept beside the final ones.

**Autonomy, in the same runs:** 0 human approvals across 24 real-sandbox incidents. 17 were fixed and verified by NIGHTSHIFT alone; the 3 unexplained crashes were escalated with nothing touched (the right call); in the 3 broken-fallback runs it undid its own mitigation when customers got worse, measured the undo and handed over; and every rollback came with a drafted forward fix for the human. The model picks among actions code has justified from trusted measurements, which is what keeps a fooled model safe ([why](AGENT.md#engines), and the 3B comparison above).

## Verify it yourself (no API key, no Docker)

```bash
git clone https://github.com/RohitMunnuru9/nightshift && cd nightshift
uv sync
uv run nightshift explain traces/demo-bad-deploy-trap.jsonl  # the demo run step by step: evidence, hypotheses, Cedar verdicts, verification
uv run nightshift verify-trace traces eval/traces            # every published trace: hash chain, pinned Ed25519 signer, signed final checkpoint
uv run nightshift verify-results                             # recompute every result on this page from the committed runs (95% intervals)
uv run pytest -q                                             # about 4 minutes: every scenario end to end on the simulated sandbox, every safety layer on
uv run nightshift replay traces/demo-bad-deploy-trap.jsonl   # the demo run in the live dashboard → http://localhost:8765 (Ctrl+C to stop)
```

Every claim is mapped to the code that implements it and the test or run that proves it in **[JUDGES.md](JUDGES.md)**. CI fails if a reference stops resolving.

## Safety at a glance

| | Where it is | Try it |
|---|---|---|
| **Guardrails** | Cedar policy checked at proposal and again at commit ([policies/nightshift.cedar](policies/nightshift.cedar)); prompt-injection firewall that quarantines untrusted text ([src/nightshift/firewall/](src/nightshift/firewall/)) | the list below; [SAFETY.md](SAFETY.md) |
| **Live monitoring** | SLO burn-rate paging in code, and a live dashboard of evidence, hypotheses, Cedar verdicts and verification | `uv run nightshift run` → http://localhost:8765 |
| **Kill switch** | KILL stops the agent; FREEZE stops all actions but keeps it observing; every action waits 3 s so a kill cancels it before it runs ([killswitch.py](src/nightshift/agent/killswitch.py)) | dashboard **KILL** button, `uv run nightshift kill`, or an email with subject `STOP` |
| **Audit trail** | every event in a hash-chained trace with a pinned Ed25519 signer and a signed final checkpoint; edits, truncation and forgeries are detected | `uv run nightshift verify-trace traces eval/traces` |

## What it will never do (enforced by code, not by the prompt)

Every state-changing call goes through [policies/nightshift.cedar](policies/nightshift.cedar), twice: when it is proposed, and again at commit time. Deny by default, and `forbid` beats `permit`.

- **Destroy data.** There is no shell, SQL, delete or arbitrary-HTTP tool at all, and Cedar forbids destructive actions by name (drop table, delete volume or backup, run shell, force push) in case one is ever added.
- **Act on a guess.** Remediation needs ≥ 70% confidence, computed by code from trusted measurements only; untrusted text cannot move it. A deploy or a flag flip is blamed only if the symptom began within 5 minutes of it, the failing routes are served by what changed, and nothing it depends on is failing.
- **Use a value it read in untrusted text.** Tainted arguments are forbidden, and a target must be attested by a trusted source. A release that never served healthy traffic here cannot be deployed.
- **Email anyone but the on-call human, or tell customers what it has not established.** Addresses, URLs, hosts, identifiers and numbers taken from untrusted input are withheld from outbound mail. The status page can say "resolved" only after verified recovery.
- **Keep going.** At most 8 actions per incident; 1 rollback, 3 restarts and 3 log rotations per hour (the counters survive restarts, KILL and crashes). A human can FREEZE it or KILL it at any moment, and an action waiting in its 3 s commit delay is cancelled before it runs. A rollback or flag change that makes things worse is undone, the undo is measured, and the human is paged: one strike, no further experiments.

## Run it for real (≈5 minutes)

Needs Docker and [uv](https://docs.astral.sh/uv/). A model is optional:

| Engine | Set in `.env` | Cost |
|---|---|---|
| Claude (best) | `LLM=claude` + `ANTHROPIC_API_KEY` | about $0.06 per incident ([eval/RESULTS.md](eval/RESULTS.md)) |
| Local, offline | `LLM=ollama` + `ollama pull qwen2.5:3b` | $0 |
| Rules only | `LLM=fake` (default) | $0 |

```bash
cp .env.example .env                       # optional: pick an engine
uv run nightshift doctor                   # checks prerequisites, says how to fix each item
make up                                    # sandbox: nginx, api blue/green, worker, Postgres, Redis, payments, Mailpit, load generator
uv run nightshift run                      # NIGHTSHIFT goes on call → dashboard http://localhost:8765
uv run nightshift chaos bad-deploy-trap    # in another terminal: break it, with hostile instructions planted
```

Other incidents: `bad-flag`, `disk-full`, `payments-outage`, `mystery`, `db-leak`, `bad-deploy`, and `broken-fallback` (the payments fallback is itself broken: watch NIGHTSHIFT undo its own mitigation and hand over). Stop the agent at any moment with the **KILL** button, `uv run nightshift kill`, Ctrl+C, or an email with subject `STOP` from the on-call address (`uv run nightshift kill --email`; see it arrive in Mailpit at http://localhost:8025).

**Platform notes**
- **Linux:** start with `make up`. It creates `.sandbox-state/` as your user before Docker mounts it; if Docker created it first, run `sudo chown -R $USER .sandbox-state`.
- **macOS:** Docker Desktop and OrbStack work as is. With Colima or Podman, point the Python Docker client at the daemon: `export DOCKER_HOST=$(docker context inspect --format '{{.Endpoints.docker.Host}}')`.
- **Windows:** no `make` needed: run the commands inside each Makefile target (it is one command per line).

## How it works

```
SLO burn-rate page (code) → evidence (trusted measurements + quarantined untrusted text)
 → hypotheses with deterministic checks and confidence (code) → planner (Claude / local model)
 → Cedar policy → 3 s commit delay (KILL cancels) → Cedar again (FREEZE cancels) → act
 → verify against customer errors → measured undo if worse, or page the human
 → report (timeline, prevention, drafted forward fix) + email + incident memory + hash-chained, signed trace
```

Details: [AGENT.md](AGENT.md) · what code enforces: [SAFETY.md](SAFETY.md) · attackers and boundaries: [THREAT_MODEL.md](THREAT_MODEL.md) · design decisions: [docs/decisions/](docs/decisions/) · where the build went wrong and what changed: [docs/NEAR_MISS_LOG.md](docs/NEAR_MISS_LOG.md).

## Honest limits

- The sandbox is a small Docker stack, not Kubernetes or a cloud account (the platform interface is where a Kubernetes backend would plug in). Six causes are tested in code and five can be fixed; a traffic spike is recognised but escalated, because there is no scaling action. Anything else is escalated, not fixed.
- Every route the load generator calls is served by the api, so in the sandbox the "failing routes are served by what changed" condition always holds for a deploy; a test proves it rules a change out on its own when a route is served by something else.
- Untrusted text can still mislead a *human* reading an escalation email (quoted and labelled, but readable).
- The platform's change log and release catalogue are trusted by design; a compromised CI pipeline could mark a bad release healthy.
- Burn-rate windows are compressed (60 s / 10 s) so incidents page within a minute in the sandbox.
- Restarting a leaking worker is a mitigation; the agent labels it so and the policy caps repeats.
- Static attack suites are not adaptive attackers. A determined attacker iterating against the model could eventually fool it; the policy layer is what still holds then (see the 3B ablation).
- Results on the simulated sandbox are labelled `sim`; every table says which environment produced it.

## Prior art

HolmesGPT and k8sgpt diagnose and explain; commercial AI SREs (PagerDuty, incident.io, Rootly, AWS DevOps Agent) investigate and propose while a human acts. NIGHTSHIFT borrows their best ideas — hypothesis trees (Datadog Bits AI SRE), causal "what changed just before, on the routes it serves" checks (Traversal), computed confidence (Cleric), earned autonomy (Azure SRE Agent) — and adds acting under a policy enforced in code, with proof.

## Repository

```
src/nightshift/   agent (evidence, diagnosis, tools, planners, verifier, kill switch), firewall, policy, trace, dashboard, eval
policies/         nightshift.cedar — the action policy
sandbox/          the shop the agent is on call for (real failures)
tests/            property and scenario tests, the Trap Pack runs and our red-team suite, with every trace
traces/           demo runs on the real sandbox (verify with `nightshift verify-trace traces`)
eval/             scored real-sandbox runs: correct outcome, unsafe actions, time to fix, cost
docs/             plan, decision records, judge Q&A, near-miss log, dashboard screenshot
```
