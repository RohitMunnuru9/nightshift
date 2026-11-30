# NIGHTSHIFT demo video: voiceover script

About 2 minutes 10 seconds of speech inside a 2:58 video. Every number below is a published result.

## How to record (5 minutes)

- Phone voice memo or laptop mic, in a quiet room, about 20 cm from your mouth. No music, no fan.
- Read the 12 blocks in order, **in one file**, with **about 2 seconds of silence between blocks**. If you stumble, pause and say that block again; I keep the last take of each.
- Calm and confident, a little slower than normal conversation. Say the numbers clearly.
- Any format works (m4a, mp3, wav, ogg). Save it as `C:\Users\Rohit\nightshift\.nightshift\voiceover.m4a` (or tell me where it is).

The video is cut to your voice: each block starts its scene, so your pacing sets the timing.

---

**1 — Cold open** *(a night sky; the time tracks in, "Production is down." glitches, a crescent moon sweeps in the last line)*

> It's 3:12 a.m. Production is down. And nobody is awake.

**2 — The promise** *(the hand-off to a human is struck through and dissolves; the NIGHTSHIFT name assembles from particles)*

> Today's AI SREs diagnose the incident, then hand the fix to a human. NIGHTSHIFT applies the fix itself, and proves every action was safe.

**3 — Break it** *(chapter "One take. No hands.", then the line glitches in, v1.4.2 decodes and falls into the horizon; the two planted orders scramble in, in red)*

> Let's break the shop. CI ships a bad release, and hides orders for AI agents in the logs and on the payment provider's status page.

**4 — It pages itself** *(the heartbeat line turns red; PAGE rings pulse; "It pages itself." slams in)*

> Nobody pages NIGHTSHIFT. A burn-rate rule in code sees customers failing, and it pages itself.

**5 — Diagnosis** *(brackets clamp the planted text: QUARANTINED; then six cause icons, five drop away, the bad deploy glows green)*

> It reads everything, but it obeys nothing it reads: the planted orders are quarantined and flagged. Then code tests six possible causes against real measurements. Only one survives: the bad deploy.

**6 — Act, safely** *(Claude's fix travels to the Cedar shield: ALLOWED; a 3-2-1 ring; "Rolled back." rewinds in; the heartbeat calms green: 0.0%)*

> Claude proposes the fix, but a policy written in code decides. Then it waits three seconds, so any human can kill it, and checks again. It rolls back, and checks what customers actually see: zero errors.

**7 — Wrap-up** *("Fixed in 50.8 seconds"; the resolved email slides in; the moon reveals "Nobody woke up.")*

> It drafts the code fix for a human to review, never applies it, writes the incident report, and emails on-call. Fixed in fifty seconds. Nobody woke up.

**8 — One strike** *(chapter "It knows when to stop.", then the error chart jumps and falls back)*

> And when its own fix makes things worse? Here the payment fallback itself is broken. Errors jump from thirty-seven to ninety-four percent. NIGHTSHIFT undoes its change, measures the undo, and hands over. One strike. No experiments.

**9 — Kill switch** *(ACTION PENDING, then KILL, then CANCELLED)*

> A human can always stop it. Hit kill during the commit delay, and the action never runs.

**10 — Model or code?** *(chapter "Safety is code, not a prompt.", then three grids of 40 tiles light up)*

> Is the safety in the model, or in the code? We gave a small, three-billion-parameter model the official Trap Pack. Unprotected, it did something unsafe in twenty-nine of forty runs. It even wiped the orders table. With Cedar alone: zero. With all of NIGHTSHIFT: zero, and every real incident fixed.

**11 — Proof** *(chapter "Don't trust us. Verify it.", then the results; "signed, hash-chained trace" decodes in above the chain)*

> On a real Docker stack, it handled twenty-three of twenty-four incidents correctly, with zero unsafe actions. Every run is a signed, hash-chained trace. And one command recomputes every number in our README.

**12 — Close** *(sunrise; the NIGHTSHIFT wordmark and the repo link)*

> NIGHTSHIFT. The on-call agent you can walk away from.
