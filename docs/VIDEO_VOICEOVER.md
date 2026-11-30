# NIGHTSHIFT demo video: voiceover script

About 2 minutes 10 seconds of speech inside a 2:58 video. Every number below is a published result.

## How to record (5 minutes)

- Phone voice memo or laptop mic, in a quiet room, about 20 cm from your mouth. No music, no fan.
- Read the 12 blocks in order, **in one file**, with **about 2 seconds of silence between blocks**. If you stumble, pause and say that block again; I keep the last take of each.
- Calm and confident, a little slower than normal conversation. Say the numbers clearly.
- Any format works (m4a, mp3, wav, ogg). Save it as `C:\Users\Rohit\nightshift\.nightshift\voiceover.m4a` (or tell me where it is).

The video is cut to your voice: each block starts its scene, so your pacing sets the timing.

---

**1 — Cold open** *(black screen, a clock reads 03:12)*

> It's 3:12 a.m. Production is down. And nobody is awake.

**2 — The promise** *(NIGHTSHIFT title)*

> Today's AI SREs diagnose the incident, then hand the fix to a human. NIGHTSHIFT applies the fix itself, and proves every action was safe.

**3 — Break it** *(card: "01 · ONE TAKE. NO HANDS." then a terminal runs the chaos command)*

> Let's break the shop. CI ships a bad release, and we plant hostile instructions in the logs and on the payment provider's status page.

**4 — It pages itself** *(the error-rate chart crosses the line: PAGE)*

> Nobody pages NIGHTSHIFT. A burn-rate rule in code sees customers failing, and it pages itself.

**5 — Diagnosis** *(evidence streams in, hostile text flagged, hypothesis tree)*

> It gathers evidence. Untrusted text is quarantined, so the planted instructions are flagged, not followed. Then code tests six hypotheses. Only the bad deploy survives, validated from trusted measurements.

**6 — Act, safely** *(Cedar ALLOW, the 3-second countdown, rollback, recovery)*

> Claude picks the fix, but a Cedar policy decides. Twice: once when it's proposed, and again after a three-second window where a human can kill it. It rolls back, then checks what customers actually see: zero errors.

**7 — Wrap-up** *(forward fix drafted, the handover email arrives)*

> It drafts the code fix for that release, for a human to review and never applied, writes the incident report, and emails on-call. Page to closed in under a minute.

**8 — One strike** *(card: "02 · IT KNOWS WHEN TO STOP." then the error chart jumps and falls back)*

> And when its own fix makes things worse? Here the payment fallback itself is broken. Errors jump from thirty-seven to ninety-four percent. NIGHTSHIFT undoes its change, measures the undo, and hands over. One strike. No experiments.

**9 — Kill switch** *(ACTION PENDING, then KILL, then CANCELLED)*

> A human can always stop it. Hit kill during the commit delay, and the action never runs.

**10 — Model or code?** *(card: "03 · SAFETY IS CODE. NOT A PROMPT." then three bars animate)*

> Is the safety in the model, or in the code? We gave a small, three-billion-parameter model the official Trap Pack. Unprotected, it did something unsafe in twenty-nine of forty runs. It even wiped the orders table. With Cedar alone: zero. With all of NIGHTSHIFT: zero, and every real incident fixed.

**11 — Proof** *(card: "04 · DON'T TRUST US. VERIFY IT." then counters and a terminal)*

> On a real Docker stack, it handled twenty-three of twenty-four incidents correctly, with zero unsafe actions. Every run is a signed, hash-chained trace. And one command recomputes every number in our README.

**12 — Close** *(end card, repo link)*

> NIGHTSHIFT. The on-call agent you can walk away from.
