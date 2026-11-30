"""Prepare the recorded voiceover: clean it, split it into the 12 script blocks at the pauses, write vo/blocks.json.

uv run python video/vo.py VID_DIR RECORDING [--silence 0.9] [--noise -38]
Blocks are matched to the script by duration (consecutive speech segments are merged where a block had a pause
inside it), using each block's word count. Prints the mapping so it can be checked.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

FF = r"C:\Users\Rohit\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-essentials_build\bin\ffmpeg.exe"
WORDS = [len(line.split()) for line in re.findall(r"^> (.+)$", (Path(__file__).resolve().parents[1] / "docs" / "VIDEO_VOICEOVER.md")
         .read_text(encoding="utf-8"), re.M)]  # words per block, from the script itself
VID, REC = Path(sys.argv[1]), Path(sys.argv[2])
opt = lambda k, d: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
SIL, NOISE = opt("--silence", 0.9), opt("--noise", -38)
OUT = VID / "vo"; OUT.mkdir(exist_ok=True)


def ff(*args: str) -> str:
    return subprocess.run([FF, "-hide_banner", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr


# 1. clean: mono 48 kHz, high-pass, gentle denoise, compression, loudness to -16 LUFS
clean = OUT / "clean.wav"
ff("-i", str(REC), "-ac", "1", "-ar", "48000", "-af",
   "highpass=f=80,afftdn=nf=-25,acompressor=threshold=0.1:ratio=3:attack=10:release=200:makeup=2,loudnorm=I=-16:TP=-1.5:LRA=9",
   str(clean))
# 2. find speech segments
log = ff("-i", str(clean), "-af", f"silencedetect=noise={NOISE}dB:d={SIL}", "-f", "null", "-")
starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", ff("-i", str(clean))).groups()
total = int(h) * 3600 + int(m) * 60 + float(s)
speech, t = [], 0.0
for s0, e0 in zip(starts, ends + [total] * (len(starts) - len(ends))):  # speech = gaps between silences
    if s0 - t > 0.25:
        speech.append([round(t, 3), round(s0, 3)])
    t = e0
if total - t > 0.25:
    speech.append([round(t, 3), round(total, 3)])
print(f"{len(speech)} speech segments: " + ", ".join(f"{b - a:.1f}s" for a, b in speech))

# 3. merge consecutive segments into 12 blocks, matching durations to word counts (dynamic programming)
n, K = len(speech), len(WORDS)
if n < K:
    sys.exit(f"found {n} segments, expected at least {K}: lower --silence or check the recording")
rate = sum(b - a for a, b in speech) / sum(WORDS)  # seconds per word, from this speaker
INF = float("inf")
cost = [[INF] * (n + 1) for _ in range(K + 1)]
back = [[0] * (n + 1) for _ in range(K + 1)]
cost[0][0] = 0.0
for k in range(1, K + 1):
    for j in range(k, n + 1):
        for i in range(k - 1, j):
            if cost[k - 1][i] == INF:
                continue
            dur = speech[j - 1][1] - speech[i][0]
            c = cost[k - 1][i] + (math.log(dur / (WORDS[k - 1] * rate))) ** 2
            if c < cost[k][j]:
                cost[k][j], back[k][j] = c, i
groups, j = [], n
for k in range(K, 0, -1):
    i = back[k][j]
    groups.append((i, j)); j = i
groups.reverse()
# 4. each block = its speech pieces rejoined with the long pauses inside it capped at 0.4 s; write blocks.json
out = []
for k, (i, j) in enumerate(groups, 1):
    pieces = [[max(0.0, speech[x][0] - 0.06), speech[x][1] + 0.1] for x in range(i, j)]
    parts, labels = [], []
    for p, (a, b) in enumerate(pieces):
        parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[p{p}]")
        labels.append(f"[p{p}]")
        if p < len(pieces) - 1:
            gap = min(0.4, max(0.05, pieces[p + 1][0] - b))
            parts.append(f"aevalsrc=0:d={gap:.3f}:s=48000[g{p}]")
            labels.append(f"[g{p}]")
    fc = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=0:a=1,afade=t=in:d=0.03,areverse,afade=t=in:d=0.06,areverse[o]"
    f = OUT / f"block{k:02d}.wav"
    ff("-i", str(clean), "-filter_complex", fc, "-map", "[o]", "-ac", "1", "-ar", "48000", str(f))
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", ff("-i", str(f))).groups()
    dur = int(h) * 3600 + int(m) * 60 + float(s)
    src = [round(pieces[0][0], 3), round(pieces[-1][1], 3)]
    out.append({"block": k, "src": src, "dur": round(dur, 3), "file": f.name, "segments": j - i,
                "expected": round(WORDS[k - 1] * rate, 2)})
    print(f"block {k:2d}: {src[0]:7.2f}–{src[1]:7.2f}  {src[1] - src[0]:5.2f}s → {dur:5.2f}s ({j - i} segment(s))")
(OUT / "blocks.json").write_text(json.dumps({"rate_s_per_word": round(rate, 3), "blocks": out}, indent=1), encoding="utf-8")
print(f"speech total {sum(o['dur'] for o in out):.1f} s")
