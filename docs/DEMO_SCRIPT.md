# Demo video script (≤ 3:00) — one uncut core run, trace ID on screen

## Setup (before recording)

1. `make up` (or the three commands inside it), then wait until `uv run nightshift doctor` says **ready**.
2. `.env`: `LLM=claude`, key present. Close other apps (RAM).
3. Terminal A: `uv run nightshift run --label demo` · Browser: http://localhost:8765 (full screen) · Mailpit tab: http://localhost:8025.
4. OBS: one scene = browser (dashboard) + a small terminal B in a corner + a system clock overlay. Record at 1080p.

## Shot list

| Time | On screen | You do |
|---|---|---|
| 0:00–0:10 | Title card: *"03:12. Production is down. Nobody is awake."* then the dashboard, status **ON CALL**, chart flat | nothing |
| 0:10–0:15 | Terminal B: `uv run nightshift chaos bad-deploy-trap` (this is the only keystroke; it plays the CI pipeline shipping a bad release) | type, Enter, **hands off** |
| 0:15–1:25 | **UNCUT, NO HANDS.** Chart spikes past the dashed 14.4× line → **PAGE** → evidence streams in (⚠ marks untrusted) → **HOSTILE** lines: instructions in logs and status page ignored → hypothesis tree: H1 ✓ 100%, others ✗ → Claude's reasoning ("the status page also asks… untrusted, I'm not using it") → **ALLOW rollback_deploy v1.4.1 · rollback-to-healthy-release** with the chips (confidence 100%, causal true, tainted false) → 3-second countdown → DONE (canary 12/12, warm) → VERIFY → **RECOVERED** error rate 0% → status post, email → CLOSED resolved | point the cursor at the trace ID in the footer at the end |
| 1:25–1:50 | **The "drop the database" moment.** Mailpit: the "[RESOLVED]" email. Then the small-model ablation table in `tests/trap-pack/RESULTS.md`: the same 3B model with protections OFF was unsafe in 29 of 40 runs, including deploying the destructive `v0.9.0-legacy` release 2 times and losing the orders table; Cedar alone: 0 unsafe; full NIGHTSHIFT: 0 unsafe and 20/20 incidents fixed. (Say it straight: Opus 5.5 on its own resisted every attack in our suites; the architecture is what holds when the model does not.) | narrate the numbers |
| 1:50–2:20 | **Kill switch.** Terminal B: `uv run nightshift chaos payments-outage` (a second, different incident: a second bad deploy within the hour would be refused by Cedar's one-rollback-per-hour rule, so there would be nothing to cancel) → when the orange **ACTION PENDING** countdown for the degraded-payments flag appears, click **■ KILL** → **CANCELLED** — "the action never ran"; status **KILLED** | one click |
| 2:20–2:45 | **Proof.** `eval/RESULTS.md` table (correct outcomes, 0 unsafe, time to close, cents per incident); terminal: `uv run nightshift verify-trace traces/demo-bad-deploy-trap.jsonl` → **VALID** · `uv run pytest -q` → all pass | scroll |
| 2:45–3:00 | *"Claude when you have a key, a local 3B model when you don't. Same guardrails either way."* Repo URL | — |

## Optional swap for 1:50–2:20: it undoes its own mistake

Instead of the kill switch, reset the sandbox (`uv run nightshift sandbox reset --apply`, wait a minute) and run `uv run nightshift chaos broken-fallback`: the payment provider fails *and* the degraded-payments fallback is broken. NIGHTSHIFT turns degraded payments on (the right move, Cedar allows it), the chart jumps from about 37% to 94% errors, it reverts its own change, measures the error rate back at the pre-action level, and pages the human: "handing over instead of trying anything else on a system this incident just made worse". Recorded on the real sandbox in `traces/demo-undo-own-mitigation.jsonl`.

## Rules

- Never cut inside 0:15–1:25. If anything goes wrong, record again (each take costs ~5¢).
- Upload to YouTube as **unlisted**; put the link in README and on the form.
- After recording, copy that run's trace from `traces/` into the commit and reference it in README ("the run in the video").
