"""Entrypoints for screened studies. Only a fixed local replay runs by default."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import _load
from .drivers import CommandDriver
from .pipeline import limits, replay, research
from .taste import OBJECTIVES, run_taste_study


def register_research(sub):
    bench = sub.add_parser("taste-demo", help="compare five selectors on the rTaste archive")
    bench.add_argument("--directory", type=Path, required=True)
    bench.add_argument("--objective", choices=tuple(OBJECTIVES), default="good_bno")

    run = sub.add_parser("research", help="screen questions, plan, run and draft an evidence-linked study")
    run.add_argument("--directory", type=Path, required=True, help="new output directory, or a planned run to resume")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="complete offline replay on 415 archived experiments")
    source.add_argument("--brief", type=Path, help="dated local brief with paths to text sources")
    source.add_argument("--topic", help="research direction (also specify a public --arxiv-query)")
    source.add_argument("--resume", action="store_true", help="use this directory's accepted design and original limits")
    run.add_argument("--objective", choices=tuple(OBJECTIVES), help="rTaste label for --demo")
    run.add_argument("--arxiv-query", help="send only this public query to arXiv")
    run.add_argument("--limit", type=int, help="papers to retrieve, 1 to 20 (default 5)")
    backend = run.add_mutually_exclusive_group()
    backend.add_argument("--codex", action="store_true", help="use the installed Codex CLI in read-only mode")
    backend.add_argument("--model", help="Chat Completions model for planning and experimental roles")
    backend.add_argument("--models", type=Path, help="role routing JSON, requires --project-budget")
    run.add_argument("--project-budget", type=Path, help="existing project ledger to charge with --models")
    backend.add_argument("--agent-command", help="JSON argv of a trusted external adapter (requires --allow-execution)")
    run.add_argument("--base-url", help="chat API root including /v1 (default http://127.0.0.1:11434/v1)")
    run.add_argument("--use-env-proxy", action="store_true", help="use HTTPS_PROXY for HTTPS chat via CONNECT")
    run.add_argument("--max-output-tokens", type=int, help="set max_completion_tokens for each chat request")
    run.add_argument("--api-key-env", help="name of a dedicated provider key environment variable")
    run.add_argument("--judge-model", action="append", help="repeat three times for alternate judges at this endpoint")
    run.add_argument("--agent-timeout", type=float, default=120, help="timeout per adapter call (seconds)")
    run.add_argument("--seed", type=int, help="initial order for the blind panel (default 42)")
    run.add_argument("--design-note", help="additional protocol requirements for the design stage only")
    run.add_argument("--max-cycles", type=int, help="total proposed search cycles across experiments (default 3)")
    run.add_argument("--max-evaluations", type=int, help="total evaluator invocations, including final (default 32)")
    run.add_argument("--patience", type=int, help="stop search after N cycles without promotion (0 disables)")
    run.add_argument("--plan-only", action="store_true", help="stop before any generated experiment runs")
    run.add_argument("--allow-execution", action="store_true", help="allow trusted local adapter and experiment code")


def _drivers(args):
    if args.models:
        from .budget import Budget
        from .model_router import ModelRouter
        if (args.base_url or args.api_key_env or args.judge_model or args.use_env_proxy
                or args.max_output_tokens is not None or args.agent_timeout != 120):
            raise ValueError("Configure individual endpoints, limits and judges inside --models")
        router = ModelRouter(_load(args.models), Budget.open(args.project_budget), shared=True)
        return router, [router.judge(i) for i in (1, 2, 3)]
    if args.model:
        from .llm import ChatDriver
        if args.judge_model and len(args.judge_model) != 3:
            raise ValueError("Supply exactly three --judge-model arguments or omit them")

        def chat(name):
            return ChatDriver(base_url=args.base_url or "http://127.0.0.1:11434/v1", model=name,
                              api_key_env=args.api_key_env or "OPENAI_API_KEY", timeout=args.agent_timeout,
                              use_env_proxy=args.use_env_proxy, max_output_tokens=args.max_output_tokens)
        return chat(args.model), [chat(model) for model in args.judge_model or []]
    if args.codex or args.agent_command:
        if args.base_url or args.api_key_env or args.judge_model or args.use_env_proxy or args.max_output_tokens is not None:
            raise ValueError("Chat options require --model")
        if not args.allow_execution:
            raise ValueError("External adapters require --allow-execution. Add --plan-only to skip experiments")
        if args.codex:
            from .codex_driver import CodexDriver
            return CodexDriver(timeout=args.agent_timeout), []
        command = json.loads(args.agent_command)
        if not isinstance(command, list):
            raise ValueError("--agent-command must be a JSON argv array")
        return CommandDriver(command, args.agent_timeout), []
    raise ValueError("Specify --model, --codex or --agent-command. Use --demo for an offline run")


def _run(args, chats):
    if args.command == "taste-demo":
        return run_taste_study(args.directory, objective=args.objective)
    if bool(args.models) != bool(args.project_budget) or (args.demo and args.models):
        raise ValueError("Use --models and --project-budget together on a model run")
    if (args.topic is not None) != (args.arxiv_query is not None) or (args.limit is not None and not args.topic):
        raise ValueError("Use --topic and --arxiv-query together, optionally with --limit")
    controls = (args.max_cycles, args.max_evaluations, args.patience, args.seed, args.judge_model, args.design_note)
    if (args.demo or args.resume) and any(v is not None for v in controls):
        raise ValueError("A replay or resume uses its fixed panel and limits")
    if args.demo:
        if (args.codex or args.model or args.agent_command or args.base_url or args.api_key_env
                or args.plan_only or args.use_env_proxy or args.max_output_tokens is not None):
            raise ValueError("--demo runs the complete built-in replay without external drivers")
        return replay(args.directory, args.objective or "good_bno")
    if args.objective:
        raise ValueError("--objective is only available for --demo")
    driver, judges = _drivers(args)
    if args.model:
        chats.extend([driver, *judges])
    execute = args.allow_execution and not args.plan_only
    if args.resume:
        if not execute:
            raise ValueError("Use --resume with --allow-execution to run an inspected plan")
        return research(args.directory, driver, execute=True)
    if args.directory.exists() or args.directory.is_symlink():
        raise ValueError("Choose a new directory or use --resume on a planned study")
    bounds = limits(3 if args.max_cycles is None else args.max_cycles,
                    32 if args.max_evaluations is None else args.max_evaluations, args.patience or 0)
    with TemporaryDirectory(prefix="research-inputs-") as temp:
        brief = args.brief
        retrieval = None
        if args.topic is not None:
            from .retrieval import make_brief
            brief = make_brief(Path(temp) / "corpus", args.topic, query=args.arxiv_query,
                               limit=5 if args.limit is None else args.limit)
            retrieval = _load(brief.parent / "retrieval.json")
        return research(args.directory, driver, brief=brief, judges=judges, execute=execute,
                        bounds=bounds, seed=42 if args.seed is None else args.seed, retrieval=retrieval,
                        design_note=args.design_note)


def handle_research(args):
    chats = []
    state, report = _run(args, chats)
    result = {"status": state["status"], "report": str(report)}
    if chats:
        result["usage"] = {key: sum(chat.usage[key] for chat in chats) for key in chats[0].usage}
    if "agenda/decision.json" in state["artifacts"]:
        decision = _load(report.parent / "agenda/decision.json")
        result["selected"] = decision["selected"]
        result["agenda_calls"] = state["agenda_calls"]
        if result["selected"]:
            cards = _load(report.parent / "agenda/cards.json")
            result["question"] = next(c["question"] for c in cards if c["id"] == result["selected"])
        else:
            result["reason"] = decision["reason"]
    if state["status"] in {"revision_required", "rejected"} and "literature" in state["documents"]:
        literature = state["documents"]["literature"]
        result["reason"] = (state["documents"]["gap"]["rationale"] if "gap" in state["documents"]
                            else " ".join(literature["coverage_limits"]))
        result["suggested_queries"] = literature["search_queries"]
    if "manuscript.md" in state["artifacts"]:
        result["manuscript"] = str(report.parent / "manuscript.md")
    if "synthesis" in state["documents"]:
        result["answers"] = [
            {key: row[key] for key in ("rq_id", "verdict", "answer")}
            for row in state["documents"]["synthesis"]["answers"]
        ]
    if state.get("error"):
        result["error"] = state["error"]
    if state["status"] == "planned":
        result["next"] = "Inspect experiments/*/input. Resume with the same model settings and --allow-execution."
    print(json.dumps(result, indent=2, allow_nan=False, ensure_ascii=False))
    return 0 if state["status"] in {"complete", "planned", "rejected", "revision_required"} else 1
