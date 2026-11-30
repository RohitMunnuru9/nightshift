"""Prepare the voiceover: clean it, split it into the 12 script blocks, write vo/blocks.json.

uv run python video/vo.py VID_DIR AUDIO [AUDIO ...] [--tts] [--silence 0.9] [--noise -38] [--groups 1,2,2,...]

One file: the blocks are found at the pauses (consecutive speech segments are merged where a block had a pause inside
it, matched to each block's word count). Several files are joined in name order with 2.5 s of silence between them;
exactly 12 files are taken as one block each. A folder means every audio file in it. --tts skips the denoise and
compression a microphone recording needs (text-to-speech audio is already clean). Prints the mapping so it can be checked.
"""
from __future__ import annotations

import itertools
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # the progress lines use arrows and dashes
FF = r"C:\Users\Rohit\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-essentials_build\bin\ffmpeg.exe"
WORDS = [len(line.split()) for line in re.findall(r"^> (.+)$", (Path(__file__).resolve().parents[1] / "docs" / "VIDEO_VOICEOVER.md")
         .read_text(encoding="utf-8"), re.M)]  # words per block, from the script itself
AUDIO = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus", ".webm"}
VID = Path(sys.argv[1])
opt = lambda k, d: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
SIL, NOISE, TTS, GAP = opt("--silence", 0.9), opt("--noise", -38), "--tts" in sys.argv, 2.5
recs, i, args = [], 0, sys.argv[2:]
while i < len(args):
    if args[i] in ("--silence", "--noise", "--groups"):
        i += 2; continue
    if not args[i].startswith("--"):
        p = Path(args[i])
        recs += sorted(q for q in p.iterdir() if q.suffix.lower() in AUDIO) if p.is_dir() else [p]
    i += 1
if not recs:
    sys.exit("no audio given")
OUT = VID / "vo"; OUT.mkdir(exist_ok=True)


def ff(*a: str) -> str:
    return subprocess.run([FF, "-hide_banner", "-y", *a], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr


def duration(f: Path) -> float:
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", ff("-i", str(f))).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


# 1. clean: mono 48 kHz at -16 LUFS (a microphone recording also gets a high-pass, a gentle denoise and compression)
CHAIN = "loudnorm=I=-16:TP=-1.5:LRA=9" if TTS else \
    "highpass=f=80,afftdn=nf=-25,acompressor=threshold=0.1:ratio=3:attack=10:release=200:makeup=2,loudnorm=I=-16:TP=-1.5:LRA=9"
clean, bounds = OUT / "clean.wav", None
if len(recs) == 1:
    ff("-i", str(recs[0]), "-ac", "1", "-ar", "48000", "-af", CHAIN, str(clean))
else:  # join the pieces in order with a clear pause between them, remembering where each one sits
    durs = [duration(r) for r in recs]
    ins, fc, labels = [], [], []
    for k, r in enumerate(recs):
        ins += ["-i", str(r)]
        fc.append(f"[{k}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono[a{k}]"); labels.append(f"[a{k}]")
        if k < len(recs) - 1:
            fc.append(f"aevalsrc=0:d={GAP}:s=48000,aformat=sample_fmts=fltp:channel_layouts=mono[s{k}]"); labels.append(f"[s{k}]")
    ff(*ins, "-filter_complex", ";".join(fc) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=0:a=1,{CHAIN}[o]",
       "-map", "[o]", "-ac", "1", "-ar", "48000", str(clean))
    starts = list(itertools.accumulate([0.0] + [d + GAP for d in durs[:-1]]))
    bounds = [(s, s + d) for s, d in zip(starts, durs)]
    print(f"joined {len(recs)} files: " + ", ".join(f"{r.name} {d:.1f}s" for r, d in zip(recs, durs)))
# 2. find speech segments
log = ff("-i", str(clean), "-af", f"silencedetect=noise={NOISE}dB:d={SIL}", "-f", "null", "-")
starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
total = duration(clean)
speech, t = [], 0.0
for s0, e0 in zip(starts, ends + [total] * (len(starts) - len(ends))):  # speech = gaps between silences
    if s0 - t > 0.25:
        speech.append([round(t, 3), round(s0, 3)])
    t = e0
if total - t > 0.25:
    speech.append([round(t, 3), round(total, 3)])
print(f"{len(speech)} speech segments: " + ", ".join(f"{b - a:.1f}s" for a, b in speech))

# 3. group the segments into the 12 blocks
n, K = len(speech), len(WORDS)
rate = sum(b - a for a, b in speech) / sum(WORDS)  # seconds per word, from this voice
GROUPS = [int(x) for x in sys.argv[sys.argv.index("--groups") + 1].split(",")] if "--groups" in sys.argv else None
if GROUPS:  # set by hand after checking: how many speech segments each block has
    if len(GROUPS) != K or sum(GROUPS) != n:
        sys.exit(f"--groups needs {K} counts adding up to {n} segments")
    edges = list(itertools.accumulate([0] + GROUPS))
    groups = list(zip(edges[:-1], edges[1:]))
elif bounds is not None and len(recs) == K:  # one file per block: a segment belongs to the file it sits in
    groups = []
    for k, (fa, fb) in enumerate(bounds):
        idx = [x for x, (a0, b0) in enumerate(speech) if fa - 0.05 <= (a0 + b0) / 2 <= fb + 0.05]
        if not idx:
            sys.exit(f"no speech found in {recs[k].name}")
        groups.append((idx[0], idx[-1] + 1))
else:  # match durations to word counts (dynamic programming)
    if n < K:
        sys.exit(f"found {n} segments, expected at least {K}: lower --silence or check the recording")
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
    dur = duration(f)
    src = [round(pieces[0][0], 3), round(pieces[-1][1], 3)]
    out.append({"block": k, "src": src, "dur": round(dur, 3), "file": f.name, "segments": j - i,
                "expected": round(WORDS[k - 1] * rate, 2)})
    print(f"block {k:2d}: {src[0]:7.2f}–{src[1]:7.2f}  {src[1] - src[0]:5.2f}s → {dur:5.2f}s ({j - i} segment(s))")
(OUT / "blocks.json").write_text(json.dumps({"rate_s_per_word": round(rate, 3), "blocks": out}, indent=1), encoding="utf-8")
print(f"speech total {sum(o['dur'] for o in out):.1f} s")
