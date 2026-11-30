"""Print YouTube chapter timestamps for the rendered video (from the timeline the video was cut to).

uv run python video/chapters.py VID_DIR
"""
import json
import sys
from pathlib import Path

TL = json.loads((Path(sys.argv[1]) / "timeline.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
s, b = TL["scenes"], TL["beats"]
marks = [(0, "3:12 a.m. Production is down"), (s["promise"][0], "What NIGHTSHIFT does"),
         (s["ch1"][0], "01 · One take, no hands: the live run"), (b["page"], "It pages itself"),
         (b["diag"], "Evidence, quarantined text, six hypotheses"), (b["act"], "Cedar decides, twice; rollback; verified"),
         (b["wrap"], "Forward fix, report, email"), (s["ch2"][0], "02 · It knows when to stop: undoing its own fix"),
         (s["kill"][0], "Kill switch"), (s["ch3"][0], "03 · Model or code? The 3B ablation"),
         (s["ch4"][0], "04 · Don't trust us, verify it"), (s["end"][0], "The on-call agent you can walk away from")]
for t, name in marks:
    t = int(t)
    print(f"{t // 60}:{t % 60:02d} {name}")
