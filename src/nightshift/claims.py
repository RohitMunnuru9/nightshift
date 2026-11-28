"""`nightshift claims-check`: every claim in JUDGES.md must still point at real code, tests and traces.

References in JUDGES.md look like `src/nightshift/agent/tools.py::execute_action` (a file and a symbol
that must be defined in it), `tests/test_policy.py::test_tainted_arguments_are_never_allowed`, or a plain
path such as `traces/...jsonl`. CI fails the build when any reference stops resolving, so the README can
never quietly claim more than the code does.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import ROOT

REF = re.compile(r"`((?:src|tests|policies|sandbox|traces|eval|docs|incidents)/[^`\s:]*)(?:::([A-Za-z_][\w.-]*))?`")


def check(judges: Path = ROOT / "JUDGES.md") -> tuple[list[str], list[str]]:
    if not judges.exists():
        return [], ["JUDGES.md is missing"]
    ok, problems = [], []
    for m in REF.finditer(judges.read_text(encoding="utf-8")):
        rel, symbol = m.group(1), m.group(2)
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{rel}: file does not exist")
            continue
        if symbol:
            text = path.read_text(encoding="utf-8", errors="replace")
            name = symbol.split(".")[-1]
            pattern = rf"^\s*(?:async\s+)?(?:def|class)\s+{re.escape(name)}\b|^\s*{re.escape(name)}\s*[:=]|@id\(\"{re.escape(name)}\"\)"
            hit = re.search(pattern, text, re.M)
            if not hit:
                problems.append(f"{rel}::{symbol}: symbol not found")
                continue
            line = text[:hit.end()].count("\n") + 1  # where the match ends: `^\s*` may also span blank lines above
            ok.append(f"{rel}:{line} ({symbol})")
        else:
            ok.append(rel)
    return ok, problems
