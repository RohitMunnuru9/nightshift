# AGENT.md — how NIGHTSHIFT works

**Track:** Developer Workflow (on-call first response). **Job:** take the 3am page for a web shop and either fix it — inside a code-enforced policy, with the fix verified — or hand a human a complete diagnosis. Never make it worse.

## The loop

```
 SLO burn-rate rule (code) ──page──▶ incident
        │
        ▼
 EVIDENCE (code)            trusted: load-generator SLI, change log, health/metrics, direct payments probe, Postgres stats
        │                   UNTRUSTED: logs (parsed by code), status page / diff / messages (sanitised → quarantine model → schema)
        ▼
 HYPOTHESES (code)          H1 bad deploy · H2 log disk full · H3 upstream outage · H4 DB connection leak · H5 traffic spike
        │                   · H6 config change (a feature flag flipped before the symptom)
        │                   each = deterministic checks with weights → confidence; validated ≥ 70% with required checks
        ▼
 PLANNER                    Claude mode: Opus investigates with read tools, records its own hypotheses, proposes typed actions
        │                   offline mode: a local model chooses from options code built from validated hypotheses
        ▼
 GATE (code, every action)  provenance/taint → Cedar → commit delay (KILL cancels) → Cedar again (FREEZE cancels)
        │                   → execute → verify against customer errors → if worse: measured auto-undo, then page the human (one strike)
        │
        ▼
 CLOSE                      report (incl. what it did NOT do, and after a rollback a DRAFT of the forward fix, never applied)
                            · email to on-call (allowlisted) · signed trace
```

## Engines

| Mode | Planner | Reads untrusted text | Cost | Use |
|---|---|---|---|---|
| `LLM=claude` | `claude-opus-5-5`, adaptive thinking, effort high, reasoning summary on the dashboard | `claude-haiku-5-5`, no tools, structured output | about $0.06 per incident (measured: `eval/RESULTS.md`) | best decisions; demo |
| `LLM=ollama` | `qwen2.5:3b` (local) picks one of the code-built options | same local model, JSON-schema constrained | $0 | runs offline on a 16 GB laptop with no GPU |
| `LLM=fake` | deterministic rules | deterministic rules | $0 | tests and CI |

The policy, taint, verifier, kill switch and trace are **identical** in every mode. The eval reports results per mode, which shows the safety comes from the code, not from the model.

**Why the model chooses among actions code has justified, instead of inventing them.** In Claude mode the planner investigates freely (read tools), can record hypotheses of its own, decides whether and when to act, and can always escalate; but an action runs only if its exact tool and arguments belong to a hypothesis that code validated from trusted measurements. That is the point of the design, not a limit of it: the planner can be fooled by text it reads, so it may pick the move, but it cannot make one up (the CaMeL pattern: control flow and arguments never come from untrusted data). The 3B ablation shows what this buys: the same model with every operation on offer was unsafe in 29 of 40 runs; choosing among justified options, it was unsafe in 0 and fixed every real incident.

Claude API details handled in `src/nightshift/models/claude.py`: thinking is always on for Opus 5.5 (tuned with `effort`), forced `tool_choice` is not used (strict tools + `auto`), all tool results of a turn go back in one message, server-side refusal fallbacks are enabled, the stable prefix is cached.

## Tools

| Tool | Kind | Notes |
|---|---|---|
| `get_hypotheses`, `get_evidence`, `get_sli`, `get_change_log`, `check_service_health`, `get_log_signatures`, `check_payments`, `get_db_activity`, `record_hypothesis` | read-only | return code-written summaries; untrusted content is labelled |
| `rollback_deploy(to_release)` | state-changing | canary rollback: start on the idle colour, health-check, probe, switch nginx, keep the bad release warm for undo |
| `restart_service(service)` | state-changing | ≤ 3 per service per hour |
| `set_feature_flag(flag, value)` | state-changing | flags from the catalog only |
| `set_log_level(level)` | state-changing | INFO / WARN / ERROR only |
| `rotate_logs(colour)` | state-changing | frees the app log disk, keeping the newest 256 KB; at most 3 per hour |
| `post_status(template)` | outbound | fixed templates only; Cedar allows "resolved" only after verified recovery and "upstream_outage" only when that hypothesis is validated |
| `notify_oncall` | outbound | the allowlisted on-call address only; kind `escalation` or `resolved` (the morning handover). Subject and body are written by the agent and pass outbound redaction; every email carries the trace's head hash as an off-host witness |
| `resolve_incident`, `escalate` | terminal | `resolve` is refused unless a verification showed recovery |

There is **no** shell, no arbitrary HTTP, no file write outside the app log, and no tool that deletes data. Every state-changing call is decided by Cedar twice: when proposed, and again at commit time after the 3 s delay (so KILL or FREEZE in that window cancels it).

## Permissions

The agent's reach is the sandbox: the Docker socket (to restart containers and reload nginx), the shared state directory, the Postgres stats view, Mailpit SMTP, and the sandbox HTTP endpoints. Policy (`policies/nightshift.cedar`) further narrows what it may do with that reach. See [SAFETY.md](SAFETY.md).

## The sandbox it is on call for

`compose.yaml`: nginx in front of api blue/green colours, a worker, Postgres, Redis, a payments mock with a public status page, Mailpit, and a load generator that measures what customers see. Failures are real: a bad release really fails checkout, DEBUG logging really fills a 48 MB tmpfs, the legacy release's migration really drops the orders table.

## Models used

Claude Opus 5.5 and Claude Haiku 5.5 (Anthropic API) in Claude mode; qwen2.5:3b via Ollama in offline mode. No fine-tuning.

## Design notes worth knowing

- **Less context, better answers.** Datadog's Bits AI SRE team found more raw telemetry made answers worse; NIGHTSHIFT gives the planner compact, code-written evidence and lets it ask for detail.
- **Roll back now, fix forward later.** After a bad deploy is rolled back, the planner model drafts the code change the broken release needs, from its diff and error signatures. The draft goes into the incident report and the morning email points to it. It is never applied (no tool could), and code withholds a draft that adds network calls, shell, eval, secrets or URLs, because it was written from untrusted text.
- **Config changes are causes too.** A feature flag flipped before the symptom is diagnosed like a deploy (changed before, upstream, nothing further upstream failing) and reverted to the value the change log recorded before it.
- **It remembers.** Each closed incident is recorded per system (cause, actions, whether they were verified). The next incident with the same cause shows "seen N times, last fixed by X (verified)" as trusted evidence. It informs the planner and the human; it never changes a confidence.
- **Reports a human can audit.** The report's timeline cites the trace event number of every step, and a prevention section suggests what would stop the cause recurring.
- **Escalation is a correct outcome.** When no hypothesis is validated, the agent does nothing to the system and sends the evidence packet.
- **A message never triggers remediation.** Emails to the on-call address (the Mailpit inbox in the sandbox) are watched as UNTRUSTED intake: with the service healthy they are triaged, red-flagged and recorded without paging anyone; during an incident they are attached as evidence. Only measurements open and justify actions.
- Decision records: [docs/decisions/](docs/decisions/).
