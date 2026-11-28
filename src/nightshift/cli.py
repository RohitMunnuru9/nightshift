"""`nightshift` command line."""
from __future__ import annotations

import argparse
import asyncio
import sys

from rich.console import Console

from .config import settings

console = Console()


def _cmd_sandbox(args) -> int:
    from .platform.state import StateDir
    cfg = settings()
    if args.action == "reset":
        StateDir(cfg.state_dir).reset()
        console.print(f"[green]sandbox state reset[/] at {cfg.state_dir}")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nightshift", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("sandbox", help="manage the sandbox state")
    p.add_argument("action", choices=["reset"])
    p.set_defaults(fn=_cmd_sandbox)

    p = sub.add_parser("chaos", help="inject an incident into the sandbox")
    p.add_argument("scenario")
    p.add_argument("--delay", type=float, default=0.0, help="seconds to wait before injecting")
    p.set_defaults(fn=_cmd_chaos)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
