# How the demo video is made

The video is generated from real runs, not mocked up. Everything here runs offline with Node 22, Python and ffmpeg.

| Step | File | What it does |
|---|---|---|
| Record the live run | `record_live.ps1`, `capture.mjs` | Puts NIGHTSHIFT on call on the real Docker sandbox, records the dashboard through Chrome's DevTools screencast (timestamped frames), then injects `bad-deploy-trap`. The run's signed trace is `traces/demo-video-live-run.jsonl`. |
| Record the replays | `record_replay.ps1` | Records the dashboard replaying the committed undo and kill traces; the recorder logs when each event arrives, so overlays land on the real events. |
| The handover email | `mail.mjs` | Screenshots the real email from the sandbox's mail server. |
| Assemble | `build.py` | Builds the footage index, the events' real times (from the trace), the numbers (recomputed from the committed runs, as `nightshift verify-results` does) and a timeline cut to the voiceover. |
| Motion graphics | `index.html`, `style.css`, `main.js` | Every frame is `window.__render(t)`, a pure function of time: deterministic, frame-exact. |
| Render | `render.mjs` | Renders 1920×1080 frames at 30 fps through headless Chrome. |
| Sound | `audio.mjs` | Synthesises the music bed and sound effects on the same cues. No samples. |
| Voiceover | `vo.py`, `mix.py` | Cleans the recording, splits it into the 12 blocks of `docs/VIDEO_VOICEOVER.md`, places each at its scene, ducks the music under it, and encodes the MP4. |

Footage is never sped up or slowed down without saying so: the speed is shown on screen whenever it is not 1×.
