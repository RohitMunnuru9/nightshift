"""Mix and encode: frames + voiceover blocks (placed at their scene times) + ducked music + sound effects → MP4.

uv run python video/mix.py VID_DIR OUT.mp4 [--no-vo]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

FF = r"C:\Users\Rohit\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-essentials_build\bin\ffmpeg.exe"
VID, OUT = Path(sys.argv[1]), Path(sys.argv[2])
TL = json.loads((VID / "timeline.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
use_vo = "--no-vo" not in sys.argv and (VID / "vo" / "blocks.json").exists()
inputs = ["-framerate", "30", "-i", str(VID / "frames" / "frame_%05d.jpg"), "-i", str(VID / "music.wav"), "-i", str(VID / "sfx.wav")]
if use_vo:
    blocks = json.loads((VID / "vo" / "blocks.json").read_text(encoding="utf-8"))["blocks"]
    for b in blocks:
        inputs += ["-i", str(VID / "vo" / b["file"])]
    delays = "".join(f"[{3 + i}:a]adelay={int(TL['vo'][i][1] * 1000)}:all=1,aformat=sample_rates=48000:channel_layouts=stereo[v{i}];" for i in range(len(blocks)))
    vo_mix = f"{''.join(f'[v{i}]' for i in range(len(blocks)))}amix=inputs={len(blocks)}:normalize=0,volume=1.0[vo];[vo]asplit=2[vo1][vo2];"
    fc = (delays + vo_mix + "[1:a]volume=0.42[m];[m][vo1]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=450:makeup=1[md];"
          "[2:a]volume=0.75[s];[md][s][vo2]amix=inputs=3:normalize=0,alimiter=limit=0.95[a]")
else:
    fc = "[1:a]volume=0.5[m];[2:a]volume=0.8[s];[m][s]amix=inputs=2:normalize=0,alimiter=limit=0.95[a]"
cmd = [FF, "-hide_banner", "-y", *inputs, "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-t", str(TL["duration"]),
       "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(OUT)]
r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stderr[-1500:] if r.returncode else f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB, {TL['duration']} s, voiceover: {use_vo})")
