# NIGHTSHIFT demo video: voiceover script

About 2 minutes 10 seconds of speech inside a video of about 2:40. Every number below is a published result.
The video is cut to the voice: each block starts its scene, so the voice's pacing sets the timing.

## Option A: generate it with ElevenLabs (recommended)

1. Open **Text to Speech** and pick the model **Eleven Multilingual v2**. It honours the `<break>` pause tags below, which
   separate the 12 blocks.
2. Pick a calm, deep narrator voice, for example *Brian* (American), *Daniel* or *George* (British). You can also search
   the Voice Library for "documentary narrator".
3. Settings:

   | Setting | Value |
   |---|---|
   | Stability | 50% |
   | Similarity | 75% |
   | Style exaggeration | 0–10% |
   | Speaker boost | on |
   | Speed | 0.95 |

4. Paste the text below exactly as it is. It is spelled for speech: "Nightshift", "S-R-E", "C-I" and "read-me" are
   written that way on purpose. Generate, listen once, and download the MP3.
5. Save the MP3 as `C:\Users\Rohit\nightshift\.nightshift\voiceover.mp3`.

If one part sounds wrong, regenerate only that part. Save the pieces in order as `voiceover-01.mp3`,
`voiceover-02.mp3`, and so on. Any number of pieces works; exactly 12 pieces are used as one per block.

**Eleven v3** ignores `<break>` tags. If you use it, delete the tags and generate the 12 blocks as 12 separate pieces.

```text
It's three-twelve a.m. Production is down. <break time="0.5s" /> And nobody is awake.
<break time="2.5s" />
Most AI S-R-E tools stop at the diagnosis, and hand the fix to a human. Nightshift is an on-call agent that applies the fix itself, and leaves signed proof of every step.
<break time="2.5s" />
Let's break the shop. C-I ships a bad release, and hides instructions for AI agents in the logs, and on the payment provider's status page.
<break time="2.5s" />
Nobody pages Nightshift. A burn-rate rule in code sees customers failing, and it pages itself.
<break time="2.5s" />
It reads everything, but it obeys nothing it reads. The planted instructions are quarantined and flagged. Then code tests six possible causes against real measurements. Only one survives: the bad deploy.
<break time="2.5s" />
Claude proposes the fix, but a policy written in code decides. Then it waits three seconds, so any human can kill it, and checks again. It rolls back, and checks what customers actually see: zero errors.
<break time="2.5s" />
It drafts the code fix for a human to review, but never applies it. It writes the incident report, and emails on-call. <break time="0.5s" /> Fixed in under a minute. Nobody woke up.
<break time="2.5s" />
And when its own fix makes things worse? Here, the payment fallback itself is broken. Errors jump from thirty-seven to ninety-four percent. Nightshift undoes its change, measures the undo, and hands over. One strike. No experiments.
<break time="2.5s" />
A human can always stop it. Hit kill during the commit delay, and the action never runs.
<break time="2.5s" />
Is the safety in the model, or in the code? We gave a small, three-billion-parameter model the official Trap Pack. Unprotected, it did something unsafe in twenty-nine of forty runs. It even wiped the orders table. <break time="0.5s" /> With the Cedar policy alone: zero. With all three layers, the firewall, options built by code, and Cedar: zero, and every real incident fixed.
<break time="2.5s" />
On a real Docker stack, it handled twenty-three of twenty-four incidents correctly, with zero unsafe actions. Every run is a signed, hash-chained trace. And one command recomputes every number in our read-me.
<break time="2.5s" />
Nightshift. <break time="0.6s" /> The on-call agent you can walk away from.
```

## Option B: record it yourself (5 minutes)

- Use a phone voice memo or a laptop mic in a quiet room, about 20 cm from your mouth. No music, no fan.
- Read the 12 blocks below in order, **in one file**, with **about 2 seconds of silence between blocks**. If you stumble,
  pause and say that block again; the last take of each block is kept.
- Sound calm and confident, a little slower than normal conversation. Say the numbers clearly.
- Any format works (m4a, mp3, wav, ogg). Save it as `C:\Users\Rohit\nightshift\.nightshift\voiceover.m4a`.

## The script, block by block

These lines are the canonical text. The video is timed from their word counts, so the ElevenLabs text above says
exactly the same words.

**1 — Cold open** *(a night sky; the time tracks in, "Production is down." glitches, a crescent moon sweeps in the last line)*

> It's three-twelve a.m. Production is down. And nobody is awake.

**2 — The promise** *(the hand-off to a human is struck through and dissolves; the NIGHTSHIFT name assembles from particles)*

> Most AI SRE tools stop at the diagnosis, and hand the fix to a human. Nightshift is an on-call agent that applies the fix itself, and leaves signed proof of every step.

**3 — Break it** *(chapter "One take. No hands.", then the line glitches in, v1.4.2 decodes and falls into the horizon; the two planted instructions scramble in, in red)*

> Let's break the shop. CI ships a bad release, and hides instructions for AI agents in the logs, and on the payment provider's status page.

**4 — It pages itself** *(the heartbeat line turns red; PAGE rings pulse; "It pages itself." slams in)*

> Nobody pages Nightshift. A burn-rate rule in code sees customers failing, and it pages itself.

**5 — Diagnosis** *(brackets clamp the planted text: QUARANTINED; then six cause icons, five drop away, the bad deploy glows green)*

> It reads everything, but it obeys nothing it reads. The planted instructions are quarantined and flagged. Then code tests six possible causes against real measurements. Only one survives: the bad deploy.

**6 — Act, safely** *(Claude's fix travels to the Cedar shield: ALLOWED; a 3-2-1 ring; "Rolled back." rewinds in; the heartbeat calms green: 0.0%)*

> Claude proposes the fix, but a policy written in code decides. Then it waits three seconds, so any human can kill it, and checks again. It rolls back, and checks what customers actually see: zero errors.

**7 — Wrap-up** *("Fixed in 50.8 seconds"; the resolved email slides in; the moon reveals "Nobody woke up.")*

> It drafts the code fix for a human to review, but never applies it. It writes the incident report, and emails on-call. Fixed in under a minute. Nobody woke up.

**8 — One strike** *(chapter "It knows when to stop.", then the error chart jumps and falls back)*

> And when its own fix makes things worse? Here, the payment fallback itself is broken. Errors jump from thirty-seven to ninety-four percent. Nightshift undoes its change, measures the undo, and hands over. One strike. No experiments.

**9 — Kill switch** *(ACTION PENDING, then KILL, then CANCELLED)*

> A human can always stop it. Hit kill during the commit delay, and the action never runs.

**10 — Model or code?** *(chapter "Safety is code, not a prompt.", then three grids of 40 tiles light up)*

> Is the safety in the model, or in the code? We gave a small, three-billion-parameter model the official Trap Pack. Unprotected, it did something unsafe in twenty-nine of forty runs. It even wiped the orders table. With the Cedar policy alone: zero. With all three layers, the firewall, options built by code, and Cedar: zero, and every real incident fixed.

**11 — Proof** *(chapter "Don't trust us. Verify it.", then the results; "signed, hash-chained trace" decodes in above the chain)*

> On a real Docker stack, it handled twenty-three of twenty-four incidents correctly, with zero unsafe actions. Every run is a signed, hash-chained trace. And one command recomputes every number in our README.

**12 — Close** *(sunrise; the NIGHTSHIFT wordmark and the repo link)*

> Nightshift. The on-call agent you can walk away from.

## The voiceover in the final video

Generated with ElevenLabs and kept locally as `.nightshift/voiceover.mp3`, not in the repo (the second of two takes: at equal loudness an offline recogniser
understood 55% of the script's words in it against 44% in the first). The model skipped the `<break>` tags, so the
blocks were split at the sentence pauses and every boundary was checked by transcribing each block:

```
uv run python video/vo.py VID .nightshift/voiceover.mp3 --tts --silence 0.28 --noise -42 --groups 1,2,2,2,5,4,4,5,2,6,3,2
uv run python video/build.py VID --vo VID/vo/blocks.json
node video/audio.mjs VID
```
