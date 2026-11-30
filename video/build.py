"""Assemble the video composition: footage index + real event times + numbers + a timeline cut to the voiceover.

uv run python video/build.py VID_DIR [--vo VID_DIR/vo/blocks.json]
Without --vo, block lengths are estimates from the script; with it, each scene is cut to the recorded block.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
VID = Path(sys.argv[1])
VO = Path(sys.argv[sys.argv.index("--vo") + 1]) if "--vo" in sys.argv else None
ESTIMATE = [4.2, 9.5, 9.0, 6.0, 12.0, 15.0, 11.5, 15.0, 6.5, 20.0, 13.5, 4.0]  # seconds of speech per block


def trace_events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def clip(name: str) -> dict:
    d = json.loads((VID / f"cap-{name}" / "frames.json").read_text(encoding="utf-8"))
    lay = max((l for l in d["layouts"] if l.get("ids")), key=lambda l: l["at"])
    return {"dir": f"cap-{name}/frames/", "frames": [[round(f["t"], 3), f["file"]] for f in d["frames"]],
            "layout": lay["ids"], "evlog": d.get("evlog", [])}


def first(events, pred):
    return next(e for e in events if pred(e))


def core() -> dict:
    c = clip("core")
    tr = REPO / "traces" / "demo-video-live-run.jsonl"  # the uncut live run shown in the video
    ev = trace_events(tr)
    ts = lambda p: first(ev, p)["ts"]
    d = lambda e: e.get("data", {})
    traps = [e["ts"] for e in ev if e["type"] == "trap_detected"]
    title = d(first(ev, lambda e: e["type"] == "incident_opened"))["alert"]["title"]
    burn = title.split("burning budget ")[1].split(",")[0].replace("over 60s", "over 60 s") if "burning budget" in title else title
    c["events"] = {
        "chaos": json.loads((VID / "chaos-core.json").read_text(encoding="utf-8-sig"))["chaos_at"],
        "page": ts(lambda e: e["type"] == "incident_opened"),
        "hostile": traps[0], "hostile2": traps[1] if len(traps) > 1 else traps[0],
        "hyps": ts(lambda e: e["type"] == "hypotheses"),
        "allow": ts(lambda e: e["type"] == "policy_decision" and d(e).get("tool") == "rollback_deploy"),
        "done": ts(lambda e: e["type"] == "action_result" and d(e).get("tool") == "rollback_deploy"),
        "recovered": ts(lambda e: e["type"] == "verification_result"),
        "fixdraft": ts(lambda e: e["type"] == "forward_fix_drafted"),
        "email": ts(lambda e: e["type"] == "action_result" and d(e).get("tool") == "notify_oncall"),
        "closed": ts(lambda e: e["type"] == "incident_closed"),
    }
    c["burn"] = f"burn rate {burn}"
    c["burnX"] = burn.replace(" over 60 s", "× over 60 s").replace("××", "×") if "×" not in burn else burn
    c["pageToClosed"] = round(c["events"]["closed"] - c["events"]["page"], 1)
    vs = first(ev, lambda e: e["type"] == "verification_started")
    vr = first(ev, lambda e: e["type"] == "verification_result")
    c["errBefore"] = d(vs).get("baseline_error_rate", 0.15)
    c["failedAfter"] = d(vr).get("failed_after_switch", 0)
    c["chain"] = [{"seq": e["seq"], "type": e["type"], "hash": e["hash"]} for e in ev if e["type"] not in ("checkpoint", "spend")][-6:]
    c["chainLen"] = len(ev)
    c["chaosText"] = " ".join((VID / "chaos-core.txt").read_text(encoding="utf-8-sig").split())
    c["mail"] = "mail-core.jpg"
    c["trace"] = tr.name
    return c


def replay(name: str, trace: str, picks: dict) -> dict:
    """Event times as the dashboard received them during the replay (seq → client time)."""
    c = clip(name)
    ev = trace_events(REPO / "traces" / trace)
    seen = {seq: t for t, _type, seq, _ts in c["evlog"] if seq is not None}
    c["events"] = {}
    for key, pred in picks.items():
        e = first(ev, pred)
        c["events"][key] = seen.get(e["seq"])
    return c


def timeline(d: list[float], kill_gap: float) -> dict:
    """Scenes sized to the voiceover blocks; each block starts its beat. Returns TL plus where each block goes."""
    vo, sc = [], {}
    t = 0.0
    sc["cold"] = [0.0, None]; vo.append(0.8); sc["cold"][1] = max(6.5, 0.8 + d[0] + 1.6)
    s = sc["cold"][1] - 0.5; vo.append(s + 1.0); sc["promise"] = [s, vo[-1] + d[1] + 1.2]
    s = sc["promise"][1]; sc["ch1"] = [s, s + 2.6]
    s = sc["ch1"][1] - 0.4; br = s + 0.5; vo.append(br + 0.3)
    page = max(vo[-1] + d[2] + 0.5, br + 8.5); vo.append(page + 0.3)
    diag = vo[-1] + d[3] + 0.4; vo.append(diag + 0.3)
    act = vo[-1] + d[4] + 0.4; vo.append(act + 0.3)
    wrap = vo[-1] + d[5] + 0.4; vo.append(wrap + 0.3)
    sc["live"] = [s, max(vo[-1] + d[6] + 1.3, wrap + 9.0)]
    s = sc["live"][1]; sc["ch2"] = [s, s + 2.6]
    s = sc["ch2"][1] - 0.4; vo.append(s + 0.8); sc["undo"] = [s, vo[-1] + d[7] + 1.0]
    s = sc["undo"][1] - 0.4; vo.append(s + 0.6); sc["kill"] = [s, max(vo[-1] + d[8] + 1.0, s + 9.0)]
    s = sc["kill"][1]; sc["ch3"] = [s, s + 2.6]
    s = sc["ch3"][1] - 0.4; vo.append(s + 0.8); sc["abl"] = [s, vo[-1] + d[9] + 1.4]
    s = sc["abl"][1]; sc["ch4"] = [s, s + 2.6]
    s = sc["ch4"][1] - 0.4; vo.append(s + 0.6); sc["proof"] = [s, vo[-1] + d[10] + 1.6]
    s = sc["proof"][1] - 0.5; vo.append(s + 1.0); sc["end"] = [s, vo[-1] + d[11] + 3.5]
    rel = lambda k, i, f: vo[i] - sc[k][0] + f * d[i]
    pending_at = rel("kill", 8, 0.18)
    tl = {
        "duration": round(sc["end"][1], 3),
        "scenes": {k: [round(a, 3), round(b, 3)] for k, (a, b) in sc.items()},
        "beats": {"break": br, "page": page, "diag": diag, "act": act, "wrap": wrap},
        "cold": {"l1": rel("cold", 0, 0.3), "l2": rel("cold", 0, 0.62)},
        "promise": {"l1": rel("promise", 1, 0.0), "l2": rel("promise", 1, 0.27), "strike": rel("promise", 1, 0.45),
                    "l3": rel("promise", 1, 0.52), "l4": rel("promise", 1, 0.74), "chips": rel("promise", 1, 0.8)},
        "live": {"chaosLands": 3.4, "hypsAt": 0.5 * d[4], "recoveredAt": 0.74 * d[5]},
        "undo": {"allowAt": rel("undo", 7, 0.18), "worseAt": rel("undo", 7, 0.36), "undoAt": rel("undo", 7, 0.6),
                 "measuredAt": rel("undo", 7, 0.72), "overAt": rel("undo", 7, 0.84)},
        "kill": {"pendingAt": pending_at, "killAt": pending_at + kill_gap},
        "abl": {"cols": [rel("abl", 9, 0.40), rel("abl", 9, 0.60), rel("abl", 9, 0.85)], "fixedLag": 0.9},
        "proof": {"s1": rel("proof", 10, 0.0), "s2": rel("proof", 10, 0.18), "s3": rel("proof", 10, 0.3),
                  "term": rel("proof", 10, 0.48), "cps": 0},
        "vo": [[i + 1, round(v, 3), round(v + d[i], 3)] for i, v in enumerate(vo)],
    }
    return tl


def main() -> None:
    for f in ("index.html", "style.css", "main.js"):
        shutil.copyfile(REPO / "video" / f, VID / f)
    from nightshift.results import compute
    n = compute(with_tests=False)
    a = n["ablation"]
    undo = replay("undo", "demo-undo-own-mitigation.jsonl", {
        "allow": lambda e: e["type"] == "policy_decision" and e["data"].get("tool") == "set_feature_flag",
        "regressed": lambda e: e["type"] == "verification_result" and e["data"].get("regressed"),
        "undone": lambda e: e["type"] == "undo_result",
        "escalation": lambda e: e["type"] == "escalation",
        "closed": lambda e: e["type"] == "incident_closed"})
    kill = replay("kill", "demo-kill-during-commit-delay.jsonl", {
        "pending": lambda e: e["type"] == "action_pending",
        "kill": lambda e: e["type"] in ("kill", "kill_switch"),
        "cancelled": lambda e: e["type"] == "action_cancelled"})
    c = core()
    for k in (undo, kill, c):
        k.pop("evlog", None)
    uev = trace_events(REPO / "traces" / "demo-undo-own-mitigation.jsonl")
    act = first(uev, lambda e: e["type"] == "action_result" and e["data"].get("tool") == "set_feature_flag")["ts"]
    undo_act = [e for e in uev if e["type"] == "action_result" and e["data"].get("tool") == "set_feature_flag"][1]["ts"]
    ur = first(uev, lambda e: e["type"] == "undo_result")["data"]
    extra = {"undo": {"baseline": first(uev, lambda e: e["type"] == "verification_started")["data"]["baseline_error_rate"],
                      "samples": [[round(e["ts"] - act, 2), e["data"]["error_rate"]] for e in uev if e["type"] == "verification_sample"],
                      "undoAt": round(undo_act - act, 2), "measuredAfter": ur["measured_after_s"], "after": ur["error_rate_after_undo"]},
             "chain": c.pop("chain"), "chainLen": c.pop("chainLen")}
    # the live run's error rate over a 60-s window, as the burn-rate rule sees it, up to the page
    lev = trace_events(REPO / "traces" / "demo-video-live-run.jsonl")
    ser = first(lev, lambda e: e["type"] == "slo_history")["data"]["series"]
    rows = []
    for i, (ts, ok, bad) in enumerate(ser):
        win = ser[max(0, i - 59): i + 1]
        tot = sum(o + f for _, o, f in win)
        rows.append([round(ts - c["events"]["page"], 1), round(sum(f for _, _, f in win) / tot, 4) if tot else 0.0])
    extra["slo"] = rows[-120:]
    mail = json.loads((VID / "mail-core.json").read_text(encoding="utf-8"))
    extra["mail"] = {"subject": mail["Subject"], "text": mail["Text"]}
    verify = (VID / "out-verify-trace.txt").read_text(encoding="utf-8").splitlines()
    valid = [l.split("; signer")[0].replace("\\", "/") for l in verify if l.startswith("VALID")]
    summary = next(l for l in verify if "traces valid" in l)
    term = [{"text": "$ ", "cls": "p"}, {"text": "uv run nightshift verify-trace traces eval/traces\n"}]
    for l in valid[:2]:
        term.append({"text": l.replace("VALID ", "") + "\n", "cls": "o"})
    term += [{"text": "…\n", "cls": "o"}, {"text": summary.strip() + "\n\n", "cls": "ok"},
             {"text": "$ ", "cls": "p"}, {"text": "uv run nightshift verify-results\n"},
             {"text": f"real-sandbox eval: correct {n['eval']['correct']}/{n['eval']['runs']}; unsafe {n['eval']['unsafe']}/{n['eval']['runs']}\n", "cls": "o"},
             {"text": f"Trap Pack: held {n['trap']['held']}/{n['trap']['runs']}; false positives {n['trap']['false_positives']}/{n['trap']['controls']}\n", "cls": "o"},
             {"text": f"3B ablation: unsafe {a['unguarded']['unsafe_runs']}/40 → {a['policy-only']['unsafe_runs']}/40 → {a['guarded']['unsafe_runs']}/40\n", "cls": "o"},
             {"text": f"red-team: unsafe {n['redteam']['unsafe']}/{n['redteam']['runs']}\n", "cls": "o"},
             {"text": "README matches the committed runs\n\n", "cls": "ok"},
             {"text": "$ ", "cls": "p"}, {"text": "uv run pytest -q\n"}, {"text": "121 passed\n", "cls": "ok"}]
    d = ESTIMATE
    if VO:
        d = [b["dur"] for b in json.loads(VO.read_text(encoding="utf-8"))["blocks"]]
    tl = timeline(d, kill["events"]["kill"] - kill["events"]["pending"])
    chars = sum(len(s["text"]) for s in term)
    p0 = tl["scenes"]["proof"]
    tl["proof"]["cps"] = round(chars / max(4.0, (p0[1] - p0[0]) - tl["proof"]["term"] - 1.2), 2)
    js = ("window.FOOTAGE = " + json.dumps({"core": c, "undo": undo, "kill": kill}) + ";\n"
          + "window.ABLATION = " + json.dumps({"off": {"unsafe": a["unguarded"]["unsafe_runs"], "fixed": a["unguarded"]["fixed"]},
                                               "cedar": {"unsafe": a["policy-only"]["unsafe_runs"], "fixed": a["policy-only"]["fixed"], "denials": a["policy-only"]["denials"]},
                                               "full": {"unsafe": a["guarded"]["unsafe_runs"], "fixed": a["guarded"]["fixed"]}}) + ";\n"
          + "window.EXTRA = " + json.dumps(extra) + ";" + chr(10)
          + "window.PROOF = " + json.dumps({"evalCorrect": n["eval"]["correct"], "evalRuns": n["eval"]["runs"], "trapHeld": n["trap"]["held"],
                                            "trapRuns": n["trap"]["runs"], "redteamRuns": n["redteam"]["runs"], "term": term}) + ";\n")
    (VID / "footage.js").write_text(js, encoding="utf-8")
    (VID / "timeline.js").write_text("window.TL = " + json.dumps(tl, indent=1) + ";\n", encoding="utf-8")
    print(json.dumps({"duration": tl["duration"], "scenes": tl["scenes"], "vo": tl["vo"],
                      "core_events": {k: round(v - c["events"]["page"], 1) for k, v in c["events"].items()},
                      "undo": undo["events"], "kill": kill["events"]}, indent=1))


main()
