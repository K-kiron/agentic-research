"""Explicit local commands; no implicit publication or model selection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import Campaign
from .demo import run_demo
from .drivers import CommandDriver
from .report import render_report


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agentic-research")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="run the bundled offline scripted experiment")
    demo.add_argument("--directory", required=True, type=Path, help="new directory outside your source repository")
    init = sub.add_parser("init", help="validate and snapshot a task without executing it")
    init.add_argument("--task", required=True, type=Path)
    init.add_argument("--run-dir", required=True, type=Path)
    for name in ("run", "finalize", "status", "audit", "report", "stop"):
        command = sub.add_parser(name)
        command.add_argument("run_dir", type=Path)
        if name in ("run", "finalize"):
            command.add_argument("--allow-execution", action="store_true", help="execute trusted local code")
        if name == "run":
            command.add_argument("--agent-command", required=True, help="JSON argv array; absolute executable/script paths")
            command.add_argument("--agent-timeout", type=float, default=120)
            command.add_argument("--cycles", type=int, help="maximum additional cycles for this invocation")
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            state, report = run_demo(args.directory)
            print(json.dumps({"status": state["status"], "report": str(report), "used": state["used"]}, indent=2))
            return 0 if state["status"] == "complete" else 1
        if args.command == "init":
            state = Campaign.create(args.task, args.run_dir).status()
        else:
            campaign = Campaign(args.run_dir)
            if args.command in ("run", "finalize") and not args.allow_execution:
                parser.error("this command executes local code; inspect the task and pass --allow-execution")
            if args.command == "run":
                command = json.loads(args.agent_command)
                if not isinstance(command, list):
                    raise ValueError("--agent-command must be a JSON array")
                if args.cycles is not None and args.cycles <= 0:
                    raise ValueError("--cycles must be positive")
                state = campaign.run(CommandDriver(command, args.agent_timeout), cycles=args.cycles)
            elif args.command == "finalize":
                state = campaign.finalize()
            elif args.command == "report":
                print(render_report(campaign))
                return 0
            elif args.command == "audit":
                audit = campaign.audit()
                print(json.dumps(audit, indent=2))
                return 0 if audit["ok"] else 1
            elif args.command == "stop":
                # The core checks this sentinel between bounded subprocess calls.
                (args.run_dir / "STOP").touch(exist_ok=True)
                print("Stop requested; the current bounded call may finish before it is observed.")
                return 0
            else:
                state = campaign.status()
        print(json.dumps(state, indent=2, allow_nan=False))
        return 1 if state["status"] in ("blocked", "interrupted", "final_failed") else 0
    except (ValueError, RuntimeError, OSError, TimeoutError, SyntaxError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
