"""`nightshift publish-reports DIR`: copy the incident report behind every trace in DIR next to it.

Every run writes its report to incidents/ (git-ignored, there are hundreds). Published results keep the
report of each committed trace in a `reports/` folder beside its `traces*/` folder (for the top-level
`traces/`, inside it), so a judge can read what the agent wrote for exactly the run they are looking at.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import ROOT


def publish_reports(folder: Path) -> tuple[int, int]:
    copied = missing = 0
    for trace in sorted(Path(folder).rglob("*.jsonl")):
        if not trace.parent.name.startswith("traces"):
            continue
        if any(part in ("history", "earlier", "ablation-history") for part in trace.relative_to(folder).parts):
            continue  # archived runs keep the reports published with them
        report = None
        for line in trace.read_text(encoding="utf-8").splitlines():
            if '"incident_closed"' in line:
                rel = json.loads(line)["data"].get("report")
                if rel:
                    report = Path(rel) if Path(rel).is_absolute() else ROOT / rel
        if report and report.exists():
            home = trace.parent if trace.parent.parent.resolve() == ROOT.resolve() else trace.parent.parent
            dest = home / "reports" / report.name
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(report, dest)
            copied += 1
        else:
            missing += 1
    return copied, missing
