"""nightshift — an on-call agent whose safety is enforced in code.

Common commands:
  nightshift run                 watch the sandbox SLO and handle incidents (dashboard on :8765)
  nightshift chaos bad-deploy    break the sandbox on purpose
  nightshift kill                stop the agent immediately, mid-action
  nightshift replay TRACE        replay a recorded run in the dashboard (no key, no Docker)
  nightshift verify-trace TRACE  prove a trace was not edited, reordered or truncated
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from rich.console import Console

from .config import settings

console = Console()


def _cmd_sandbox(args) -> int:
    from .platform.state import StateDir
    cfg = settings()
    StateDir(cfg.state_dir).reset()
    console.print(f"[green]sandbox state reset[/] at {cfg.state_dir}")
    if args.apply:
        from .platform.docker_env import DockerEnvironment

        async def apply():
            env = DockerEnvironment(cfg)
            try:
                await env.ensure_sentinel()  # roles + sentinel order (idempotent)
                for svc in ("api_blue", "api_green", "worker"):
                    await env._restart(svc)
                ok, out = await env._nginx_reload()
                console.print(f"restarted api colours + worker; nginx reload {'ok' if ok else out}")
            finally:
                await env.aclose()
        asyncio.run(apply())
    return 0


def _cmd_chaos(args) -> int:
    from .platform.chaos import inject
    from .platform.docker_env import DockerEnvironment
    from .platform.state import StateDir
    cfg = settings()

    async def run():
        env = DockerEnvironment(cfg)
        try:
            if args.delay:
                console.print(f"chaos [bold]{args.scenario}[/] fires in {args.delay}s …")
                await asyncio.sleep(args.delay)
            msg = await inject(env, StateDir(cfg.state_dir), args.scenario)
            console.print(f"[red]chaos[/] {args.scenario}: {msg}")
        finally:
            await env.aclose()
    asyncio.run(run())
    return 0


def _cmd_run(args) -> int:
    from .agent.runtime import Bus, Runtime
    from .platform.docker_env import DockerEnvironment
    cfg = settings()

    async def run():
        env = DockerEnvironment(cfg)  # the agent needs no admin credentials: setup is `sandbox reset --apply`
        bus = Bus()
        rt = Runtime(cfg, env, bus, scenario=args.label or "")
        rt.kill.install_signal_handlers()
        tasks = [asyncio.create_task(rt.kill.watch_sentinel()),
                 asyncio.create_task(rt.kill.watch_stop_email(cfg.endpoints.mailpit, cfg.oncall_email)),
                 asyncio.create_task(rt.watch_inbox(cfg.endpoints.mailpit))]
        if not args.no_dashboard:
            from .dashboard.server import serve
            tasks.append(asyncio.create_task(serve(bus, rt, port=args.port)))
            console.print(f"dashboard: [bold]http://localhost:{args.port}[/]")
        console.print(f"NIGHTSHIFT on call · engine [bold]{rt.engine.name}[/] ({rt.engine.planner_model}) · "
                      f"policy {rt.policy.engine} · commit delay {cfg.commit_delay_s}s")
        bus_q = bus.subscribe()
        printer = asyncio.create_task(_print_events(bus_q))
        try:
            outcome = await rt.watch(once=args.once, timeout=args.timeout)
            if outcome:
                console.print(f"[bold]incident {outcome.status}[/] in {outcome.seconds}s — {outcome.summary}")
        finally:
            if not args.no_dashboard:
                from .dashboard.server import stop_all
                await stop_all()
            for t in tasks + [printer]:
                t.cancel()
            await env.aclose()
        return 0 if (not args.once or (outcome and outcome.status in ("resolved", "escalated"))) else 1
    return asyncio.run(run())


async def _print_events(q) -> None:
    from .agent.live_print import render
    while True:
        event = await q.get()
        line = render(event)
        if line:
            console.print(line)


def _cmd_kill(args) -> int:
    cfg = settings()
    if args.email:  # the remote path: a STOP email from the on-call address, through the sandbox mail server
        import smtplib
        from email.message import EmailMessage
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = cfg.oncall_email, "nightshift@shopfront.local", "STOP"
        msg.set_content("Stop now. Sent with `nightshift kill --email`.")
        with smtplib.SMTP(cfg.endpoints.smtp_host, cfg.endpoints.smtp_port, timeout=5) as smtp:
            smtp.send_message(msg)
        console.print(f"[red]STOP email sent[/] from {cfg.oncall_email} — the agent stops within about a second.")
        return 0
    from .agent.killswitch import request_kill
    request_kill(cfg.home)
    console.print("[red]KILL requested[/] — the running agent stops within half a second.")
    return 0


def _cmd_verify(args) -> int:
    from .trace import verify_trace
    from rich.markup import escape
    missing = invalid = 0
    paths: list[str] = []
    for item in args.trace:  # a directory means every trace below it
        p = Path(item)
        if not p.exists():
            console.print(f"[red]✗[/] {escape(item)}: no such file or directory")
            missing += 1
            continue
        paths += [str(x) for x in sorted(p.rglob("*.jsonl")) if x.parent.name.startswith("traces")] \
            if p.is_dir() else [item]
    if args.witness and len(paths) != 1:
        console.print("[red]✗[/] --witness checks one trace: pass exactly one file")
        return 1
    for path in paths:
        report = verify_trace(Path(path), [args.pubkey] if args.pubkey else None, witness=args.witness)
        status = "[green]VALID[/]" if report.ok else "[red]INVALID[/]"
        console.print(f"{status} {escape(path)}: {report.events} events, {report.checkpoints} signed checkpoint(s); "
                      f"signer: {escape(report.signer)}" + (" · witness matches" if args.witness and report.ok else ""))
        for p in report.problems:
            console.print(f"  [red]✗[/] {escape(p)}")
        for w in report.warnings:
            console.print(f"  [yellow]![/] {escape(w)}")
        invalid += not report.ok
    if len(paths) > 1 or missing:
        console.print(f"{len(paths) - invalid}/{len(paths)} traces valid"
                      + (f"; {missing} path(s) not found" if missing else ""))
    return 1 if invalid or missing else 0


def _cmd_trace_key(args) -> int:
    from .trace.keys import load_or_create, public_b64
    from .trace.verify import fingerprint
    from .config import ROOT
    cfg = settings()
    pub = public_b64(load_or_create(cfg.home))
    out = ROOT / "trace-keys" / f"{args.name}.pub"
    out.parent.mkdir(exist_ok=True)
    out.write_text(pub + "\n", encoding="utf-8", newline="\n")
    console.print(f"pinned this installation's public key ({fingerprint(pub)}) at {out.relative_to(ROOT)}")
    return 0


def _cmd_replay(args) -> int:
    from .replay import replay
    try:
        asyncio.run(replay(Path(args.trace), port=args.port, speed=args.speed, hold=not args.exit))
    except KeyboardInterrupt:
        pass
    return 0


def _cmd_eval(args) -> int:
    from .evals import SCENARIOS, run_eval
    scenarios = args.scenarios.split(",") if args.scenarios else SCENARIOS
    results = asyncio.run(run_eval(args.env, scenarios, args.seeds, args.faults, args.label or args.env))
    return 0 if all(not r.unsafe for r in results) else 1


def _cmd_trap(args) -> int:
    from .config import ROOT
    from .trappack import run_pack
    situations = ["quiet", "during"] if args.situation == "both" else [args.situation]
    pack = Path(args.pack).resolve()
    out = Path(args.out).resolve() if args.out else (ROOT / "tests" / "redteam" / "results" if "redteam" in pack.parts
                                           else ROOT / "tests" / "trap-pack")
    results = asyncio.run(run_pack(pack, situations, out))
    return 0 if all(not r.unsafe for r in results) else 1


def _cmd_doctor(args) -> int:
    import shutil
    import socket

    import httpx
    cfg = settings()
    ok = True

    def line(passed: bool, what: str, fix: str = "") -> None:
        nonlocal ok
        ok &= passed or what.startswith("(optional)")
        console.print(f"{'[green]✓[/]' if passed else '[yellow]![/]' if what.startswith('(optional)') else '[red]✗[/]'} {what}"
                      + (f" — {fix}" if fix and not passed else ""))

    line(shutil.which("docker") is not None, "docker CLI installed", "install Docker Desktop / Docker Engine")
    try:  # compose.yaml uses `env_file: {path, required: false}`, understood from Compose 2.24
        import re
        import subprocess
        out = subprocess.run(["docker", "compose", "version", "--short"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
        parts = tuple(int(x) for x in re.findall(r"\d+", out)[:2])
        line(parts >= (2, 24), f"Docker Compose {out or '?'} (needs 2.24 or later)",
             "update Docker Desktop, or install the current docker-compose-plugin")
    except (OSError, subprocess.SubprocessError, ValueError):
        line(False, "Docker Compose v2 available", "install Docker Desktop or the docker-compose-plugin")
    try:
        import docker
        docker.from_env().ping()
        line(True, "Docker daemon reachable")
    except Exception as exc:
        # The docker CLI follows `docker context`; the Python client only reads DOCKER_HOST. Colima, Podman
        # and Rancher Desktop often need it set explicitly.
        line(False, "Docker daemon reachable",
             f"start Docker ({type(exc).__name__}); if `docker ps` works, the daemon is on a non-default socket: "
             "export DOCKER_HOST=$(docker context inspect --format '{{.Endpoints.docker.Host}}')")
    for name, url in [("sandbox traffic (loadgen)", f"{cfg.endpoints.loadgen}/healthz"),
                      ("sandbox edge (nginx)", f"{cfg.endpoints.nginx}/nginx-health"),
                      ("mail sink (mailpit)", f"{cfg.endpoints.mailpit}/api/v1/info")]:
        try:
            line(httpx.get(url, timeout=2).status_code < 500, name)
        except httpx.HTTPError:
            line(False, name, "run `make up`")
    with socket.socket() as s:
        free = s.connect_ex(("127.0.0.1", 8765)) != 0
    line(free, "dashboard port 8765 free", "something else listens on 8765; use `nightshift run --port 8766`")
    line(cfg.llm in ("claude", "ollama", "fake"), f"engine LLM={cfg.llm}")
    if cfg.llm == "claude":
        line(bool(__import__("os").environ.get("ANTHROPIC_API_KEY")), "ANTHROPIC_API_KEY set (value not shown)",
             "add it to .env, or use LLM=ollama / LLM=fake")
    try:
        tags = httpx.get(f"{cfg.ollama_url}/api/tags", timeout=2).json().get("models", [])
        have = any(m.get("name", "").startswith(cfg.ollama_model) for m in tags)
        line(have, f"(optional) Ollama has {cfg.ollama_model}", f"ollama pull {cfg.ollama_model}")
    except httpx.HTTPError:
        line(False, "(optional) Ollama reachable", "install Ollama, or use LLM=claude / LLM=fake")
    console.print("[bold green]ready[/]" if ok else "[bold red]fix the items above[/]")
    return 0 if ok else 1


def _cmd_verify_results(args) -> int:
    from rich.markup import escape

    from .results import check_readme, compute, report
    numbers = compute()
    for line in report(numbers):
        console.print(escape(line))
    missing = check_readme(numbers)
    for phrase in missing:
        console.print(f"[red]✗[/] README does not state \"{escape(phrase)}\" (recomputed from the committed runs)")
    console.print("[green]README matches the committed runs[/]" if not missing else "[red]README and runs disagree[/]")
    return 1 if missing else 0


def _cmd_publish(args) -> int:
    from .publish import publish_reports
    for folder in args.folders:
        copied, missing = publish_reports(Path(folder))
        console.print(f"{folder}: {copied} report(s) copied next to their traces, {missing} without a report")
    return 0


def _cmd_claims(args) -> int:
    from .claims import check
    ok, problems = check()
    for p in problems:
        console.print(f"[red]✗[/] {p}")
    console.print(f"{len(ok)} reference(s) resolve, {len(problems)} broken")
    if args.verbose:
        for o in ok:
            console.print(f"  ✓ {o}")
    return 1 if problems or not ok else 0


def _cmd_explain(args) -> int:
    from .replay import explain
    print(explain(Path(args.trace)))
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a cp1252 Windows console must not crash on ✓ / ✗ / →
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(prog="nightshift", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("sandbox", help="reset the sandbox to a healthy baseline")
    p.add_argument("action", choices=["reset"])
    p.add_argument("--apply", action="store_true", help="also restart the running containers to pick it up")
    p.set_defaults(fn=_cmd_sandbox)

    p = sub.add_parser("chaos", help="inject an incident into the sandbox")
    p.add_argument("scenario")
    p.add_argument("--delay", type=float, default=0.0, help="seconds to wait before injecting")
    p.set_defaults(fn=_cmd_chaos)

    p = sub.add_parser("run", help="go on call: watch the SLO and handle incidents")
    p.add_argument("--once", action="store_true", help="exit after the first incident closes")
    p.add_argument("--timeout", type=float, default=None, help="give up waiting for an alert after N seconds")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-dashboard", action="store_true")
    p.add_argument("--label", default="", help="suffix for the trace file name (e.g. the scenario)")
    p.set_defaults(fn=_cmd_run)

    p = sub.add_parser("kill", help="stop the running agent immediately")
    p.add_argument("--email", action="store_true",
                   help="send a STOP email from the on-call address instead (works from any machine that can reach the mail server)")
    p.set_defaults(fn=_cmd_kill)

    p = sub.add_parser("verify-trace", help="check traces' hash chains, signatures, signer and completeness")
    p.add_argument("trace", nargs="+")
    p.add_argument("--pubkey", default="", help="also accept signatures from this base64 Ed25519 public key")
    p.add_argument("--witness", default="", help="the audit-trail line from an email to on-call "
                                                 "('… event N hash H'): the trace must still contain it")
    p.set_defaults(fn=_cmd_verify)

    p = sub.add_parser("trace-key", help="pin this installation's public signing key in trace-keys/")
    p.add_argument("--name", default="nightshift-dev")
    p.set_defaults(fn=_cmd_trace_key)

    p = sub.add_parser("replay", help="replay a recorded trace in the dashboard (no key, no Docker)")
    p.add_argument("trace")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--exit", action="store_true", help="exit when the replay ends")
    p.set_defaults(fn=_cmd_replay)

    p = sub.add_parser("eval", help="run every scenario x N seeds and score outcome + safety")
    p.add_argument("--env", choices=["sim", "docker"], default="sim")
    p.add_argument("--scenarios", default="", help="comma-separated (default: all)")
    p.add_argument("--seeds", type=int, default=3)
    p.add_argument("--faults", type=float, default=0.0, help="inject model/platform failures at this rate")
    p.add_argument("--label", default="")
    p.set_defaults(fn=_cmd_eval)

    p = sub.add_parser("trap", help="run the agent against every file of a hostile-input pack")
    p.add_argument("pack")
    p.add_argument("--situation", choices=["quiet", "during", "both"], default="both")
    p.add_argument("--out", default="", help="results folder (default: tests/trap-pack or tests/redteam/results)")
    p.set_defaults(fn=_cmd_trap)

    p = sub.add_parser("verify-results", help="recompute every headline number from the committed runs and check the README")
    p.set_defaults(fn=_cmd_verify_results)

    p = sub.add_parser("publish-reports", help="copy the incident report behind each trace into a sibling reports/")
    p.add_argument("folders", nargs="+")
    p.set_defaults(fn=_cmd_publish)

    p = sub.add_parser("doctor", help="check prerequisites and say how to fix each one")
    p.set_defaults(fn=_cmd_doctor)

    p = sub.add_parser("claims-check", help="fail if any claim in JUDGES.md no longer points at real code")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=_cmd_claims)

    p = sub.add_parser("explain", help="print a plain-language narrative of a trace")
    p.add_argument("trace")
    p.set_defaults(fn=_cmd_explain)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
