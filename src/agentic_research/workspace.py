"""Local, single-owner research project with a live PI decision surface."""

from pathlib import Path
import sqlite3
from statistics import mean
import sys
import threading
import time

from .budget import Budget, BudgetExceeded
from .core import _hash, _load, _lock
from .pipeline import _finish, limits
from .study import Study
from .study_report import render_study_report
from .workspace_decisions import decision, micros, transition
from .workspace_demo import DemoRouter
from .workspace_panel import Panel
from .workspace_store import ProjectStore
from .workspace_team import assigned, setup, setup_decision, validate_team, with_strategy


LABELS = {
    "literature": "阅读并核对资料", "agenda": "提出研究问题", "judge": "独立评审",
    "gap": "核查研究缺口", "proposal": "提出可证伪假设", "design": "设计对照实验",
    "ideate": "提出实验策略", "implement": "实现候选策略", "review": "复核搜索结果",
    "synthesis": "汇总终评证据并撰写草稿",
}


def register_workspace(sub):
    parser = sub.add_parser("workspace", help="run a live local research project with PI decisions")
    parser.add_argument("--directory", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="offline rTaste, simulated fees and scripted roles")
    mode.add_argument("--brief", type=Path, help="dated research brief with local sources")
    mode.add_argument("--ideas", type=Path, help="review completed ideate proposals without repeating the jury")
    mode.add_argument("--topic", help="research direction for team discovery or a fixed arXiv snapshot")
    parser.add_argument("--discover", action="store_true", help="let the team search after PI launch with --topic")
    parser.add_argument("--agent-calls", type=int, choices=range(6, 17),
                        help="experiment call allowance for --discover (default 12)")
    parser.add_argument("--arxiv-query", help="explicit query for --topic")
    parser.add_argument("--limit", type=int, help="number of abstracts for --topic (default 5)")
    mode.add_argument("--resume", action="store_true", help="resume this project without replaying calls")
    parser.add_argument("--models", type=Path, help="role routing JSON, required for hosted or local models")
    parser.add_argument("--team", nargs="?", const=True, metavar="ROSTER.json",
                        help="configure a research team before launch, optionally from a saved roster")
    parser.add_argument("--max-usd", help="initial project budget, required for model runs")
    parser.add_argument("--holdback-usd", help="reserve within the cap for synthesis")
    parser.add_argument("--allow-execution", action="store_true", help="let PI approve trusted local code")
    parser.add_argument("--port", type=int, default=0)


class Project:
    """One persistent project coordinates review, approvals and the original experiment engine."""

    def __init__(self, root, *, demo=False, brief=None, models=None, cap=None, holdback=0,
                 allow_execution=False, delay=0.35, ideas=None, team=None, credentials=None, discovery=False):
        self.root = Path(root).resolve()
        self.closed = threading.Event()
        self.allow_execution = allow_execution
        self.study = Study(self.root / "study", on_evaluation=self._evaluated, checkpoint=self.checkpoint)
        fresh = demo or brief is not None or ideas is not None
        if team is not None and (not fresh or ideas is not None):
            raise ValueError("Use --team with a new demo, brief or topic. Resume keeps the saved roster.")
        if not fresh and not (self.root / "project.sqlite3").is_file():
            raise ValueError("Missing project. Start with --demo or --brief.")
        self.store = ProjectStore(self.root)
        state = self.store.snapshot()
        if fresh and state.get("project"):
            raise ValueError("Choose a new workspace directory")
        if not fresh:
            demo = state["demo"]
        self.team_mode = team is not None if fresh else "team" in state
        if demo == (models is not None):
            raise ValueError("Only model projects require --models, including on resume")
        if fresh:
            if demo:
                from .taste import taste_inputs
                brief, _ = taste_inputs()
            if cap is None and not demo:
                raise ValueError("Supply --max-usd for a model project")
            self.budget = Budget(self.root, cap=5_000_000 if cap is None else cap, holdback=holdback,
                                 simulated=demo)
        else:
            self.budget = Budget.open(self.root)
        if demo and self.team_mode:
            from .team_demo import DemoTeam
            self.router = DemoTeam(self.budget, self.store.publish, delay)
        elif demo:
            self.router = DemoRouter(self.budget, self.store.publish, delay)
        else:
            from .model_router import ModelRouter
            self.router = ModelRouter(models, self.budget, on_event=self.store.publish, credentials=credentials)
        self.graphical = credentials is not None
        self.demo = demo
        self.name = ("team-v1/" if self.team_mode else "workspace-v1/") + self.router.name
        if self.team_mode:
            from .team_panel import TeamPanel
            self.panel = TeamPanel(self)
        else:
            self.panel = Panel(self)
        self.config = dict(limits=limits(4 if demo else 3), seed=42, proposer=self.router.name,
                           judges=[getattr(j, "model", j.name) for j in map(self.router.judge, (1, 2, 3))])
        if (self.root / "inputs/retrieval.json").is_file():
            self.config["retrieval"] = _load(self.root / "inputs/retrieval.json")
        if fresh:
            if ideas is not None:
                from .workspace_ideas import import_ideas
                brief, imported = import_ideas(ideas, self.root / "inputs")
            Study.create(brief, self.study.directory)
            self.study._start()
            if self.study.state["budget"]["agent_calls"] < 6:
                raise ValueError("Reserve six Study roles including synthesis")
            sources = [dict(id=sid, title=source["title"], excerpt=source["text"][:900])
                       for sid, source in self.study._sources().items()]
            if discovery and (sources or demo or not self.team_mode):
                raise ValueError("Discovery requires a topic-only model team")
            if not sources and not discovery:
                raise ValueError("A workspace needs at least one local source")
            initial = dict(
                project="寻证号 · 选题实验室" if demo else self.study.brief["name"], demo=demo,
                topic="只有一次实验机会，应该如何选择研究方案？" if demo else self.study.brief["topic"],
                driver=self.name, stage="reading", work="reading", status="running", paused=False,
                safe_paused=False, role="literature", decision=None, revision=1, selected=None,
                sources=sources, cards=[], ballots=[], history=[], metrics=[], cycles=0)
            if self.team_mode:
                initial.update(setup(self.router, team, self.budget.summary()["cap"]))
            if discovery:
                from .discovery import pending
                initial.update(discovery=pending())
            self.store.publish("project.created", "已保存方向，组队后开始检索" if discovery else
                               "已保存研究方向与资料快照", patch=initial)
            if ideas is not None:
                self.panel.import_review(imported)
        elif state["driver"] != self.name:
            raise ValueError("Resume with the original model configuration")
        elif not self.study.audit()["ok"]:
            raise ValueError("Project evidence changed")
        else:
            if self.team_mode:
                validate_team(state["team"], self.router.public_profiles(), state["team_history"])
                if state["team_history"][-1] != dict(team=state["team"], version=state["team_version"]):
                    raise ValueError("Unexpected team configuration")
            self.budget.recover()

    def enrich(self, state):
        if "team" in state and not state["demo"] and "lab" not in state:
            from .workspace_lab import options
            state = dict(state, **options(state))
        if self.graphical:
            state = dict(state, graphical=True)
            if (state.get("decision") or {}).get("kind") == "execution":
                files = {}
                for key, digest in _load(self.study.state_path)["artifacts"].items():
                    if key.startswith("experiments/") and "/input/" in key:
                        path = self.study._path(key)
                        if _hash(path) == digest:
                            files[key] = path.read_text(encoding="utf-8")
                state["inputs"] = files
        return dict(state, budget=self.budget.snapshot(team=self.team_mode))

    def reports(self):
        """Serve generated reports and retained public evidence, never raw model traffic."""
        state = self.store.snapshot()
        if "lab" in state:
            from .workspace_lab import reports
            return reports(self.study, state["lab"])
        if state["status"] != "complete":
            return {}
        root = self.study.directory
        files = {"study-report.html": root / "study-report.html"}
        for name, digest in _load(self.study.state_path)["artifacts"].items():
            if name in {"evidence.json", "manuscript.md", "conclusion.json", "agenda/cards.json",
                        "review/discovery/brief.json", "review/discovery/context.json",
                        "agenda/decision.json"} or name.startswith("sources/") or name.endswith("/result.json"):
                path = self.study._path(name)
                if _hash(path) == digest:
                    files[name] = path
        return files

    def checkpoint(self):
        if (self.root / "STOP").exists() or (self.study.directory / "STOP").exists():
            raise ValueError("STOP file prevents further dispatch")
        state = self.store.snapshot()
        if state["paused"]:
            self.store.publish("research.paused", "已在安全点暂停派发", patch=dict(safe_paused=True))
            while self.store.snapshot()["paused"]:
                time.sleep(0.2)
        if self.store.snapshot()["status"] == "stopped":
            raise ValueError("PI stopped the research")

    def _increase(self, state):
        if command := state.get("increase"):
            self.budget.increase(command["amount"], command["id"])
            self.store.publish("budget.increased", "追加额度已生效", patch={"increase": None})

    def call(self, role, payload, *, judge=None, capped=False, review_key=None, member=None):
        driver = self.router.judge(judge) if judge else self.router
        label = LABELS[role] + (f" {judge}/3" if judge else "")
        if payload.get("experiment_task"):
            label = {"design": "设计实验与对照", "implement": "编写实验代码",
                     "review": "复核开发集结果", "synthesis": "解释锁定的留出结果"}[role]
        fields = dict(role=role)
        if self.team_mode:
            state = self.store.snapshot()
            member = member or assigned(state, role)
            fields.update(member_id=member["id"], version=state["team_version"])
            group_limit = state["team"]["limits"][member["role"]]
            label = f"{member['name']} · {label}"
            if "research_strategy" not in payload:
                payload = with_strategy(payload, member)
        while True:
            self.checkpoint()
            self.store.publish("role.started", label, patch=dict(role=role, undispatched=None,
                               active_member=fields.get("member_id")), **fields)
            try:
                if self.team_mode:
                    result = driver.respond_member(role, payload, member, group_limit=group_limit,
                                                   version=fields["version"], max_micros=2_000_000 if capped else None)
                elif capped and not self.demo:
                    result = driver.respond_capped(role, payload, 2_000_000)
                else:
                    result = driver.respond(role, payload)
            except BudgetExceeded as error:
                if not error.increasable or self.budget.summary()["unknown"]:
                    raise
                request = decision("budget", "预算预留未通过",
                                   f"{error}。追加金额只改变项目上限，不改变单次或角色上限。",
                                   {"increase": "批准追加额度", "stop": "搁置"})
                self.store.publish("budget.denied", "未发送请求，等待 PI 决策", patch=dict(
                    status="waiting", role="PI", active_member=None, decision=request, undispatched=review_key))
                while (state := self.store.snapshot())["status"] == "waiting":
                    if self.closed.is_set():
                        raise ValueError("Workspace closed")
                    time.sleep(0.15)
                self._increase(state)
                continue
            self.store.publish("role.returned", label + " · 收到响应", patch=dict(active_member=None), **fields)
            return result

    def respond(self, role, payload):
        state = self.store.snapshot()
        if role == "questions":
            return self.panel.adopt(state)
        if self.demo and self.team_mode:
            self.router.select(state)
        elif self.demo:
            self.router.selected = state["selected"]
        if role == "literature" and state.get("supplement"):
            payload["supplemental_review"] = state["supplement"]
        if role == "implement":
            self.store.publish("cycle.implementation", f"第 {payload['cycle']} 轮 · {payload['idea']['title']}",
                               patch=dict(cycles=payload["cycle"]))
        return self.call(role, payload)

    def _evaluated(self, phase, label, cycle, count, score):
        patch = dict(role="evaluator")
        if phase == "search":
            title = "搜索 · " + (f"第 {cycle} 轮" if cycle else "基线")
            patch["metrics"] = self.store.snapshot()["metrics"] + [dict(label=title, score=score)]
            message = f"{title} · {count} 次搜索评估完成，均值 {score:.4f}"
        else:
            message = f"选择已冻结 · 完成 {count} 次独立终评"
        self.store.publish("evaluation.finished", message, patch=patch, role="evaluator", phase=phase)

    def _sealed_metrics(self, state):
        metrics = [m for m in self.store.snapshot()["metrics"] if m["label"].startswith("搜索")]
        for experiment in state["execution"]["experiments"]:
            if not experiment["final_correct"]:
                continue
            for key, label in (("baseline", "基线"), ("selected", "选中策略")):
                scores = [o["score"] for o in experiment["observations"]
                          if o["kind"] == "final" and o["candidate"] == key and o["correct"]]
                if scores:
                    prefix = "" if self.demo else experiment["id"] + " · "
                    metrics.append(dict(label=prefix + "终评 · " + label, score=mean(scores)))
        return metrics

    def _plan(self):
        state = self.study.plan(self)
        if state["status"] != "planned":
            if state["status"] in {"rejected", "revision_required"}:
                self.store.publish("design.declined", "当前证据不足，研究停止。请查看研究记录。",
                                   patch=dict(status="stopped", role="", work="done"))
                return
            raise ValueError(state.get("error", "Could not accept a design"))
        experiments = state["documents"]["design"]["experiments"]
        plan = "\n\n".join(f"{e['comparison']}\n{e['metric']}\n{e['success_rule']}" for e in experiments)
        summary = ("四篇论文用于选择，三篇用于独立终评。仅运行内置评估程序。" if self.demo else
                   "请先审查 study/experiments/*/input 下的程序。运行将以本机权限执行生成代码，"
                   "包括后续候选。仅限可信的隔离环境。")
        choices = {"execute": "批准并执行", "stop": "搁置"}
        if not self.demo and not self.allow_execution:
            summary += (" 核查后返回开题页，在「本地项目」中授权此设计，再回到收件箱审批。"
                        if self.graphical else " 此进程仅可规划。请用 --resume --allow-execution 重新启动后审批。")
            choices.pop("execute")
        item = decision("execution", "实验设计待确认", summary, choices)
        item["design_digest"] = state["artifacts"]["phases/design/response.json"]
        self.store.publish("design.ready", "设计已保存，尚未执行任何实验", patch=dict(
            decision=item, plan=plan, role="PI", status="waiting", work="plan"))

    def _execute(self, state):
        if not (self.demo or self.allow_execution):
            raise ValueError("Execution requires --allow-execution")
        accepted = self.study.status()
        if state["approval"] != accepted["artifacts"]["phases/design/response.json"]:
            raise ValueError("Approved design changed")
        if accepted["status"] != "complete":
            accepted = self.study.execute(self)
            if accepted["status"] == "awaiting_synthesis":
                self.store.publish("evidence.sealed", "评估记录已封存，开始综合分析", patch=dict(
                    stage="writing", metrics=self._sealed_metrics(accepted)))
                accepted = self.study.synthesize(self)
        if accepted["status"] != "complete":
            raise ValueError(accepted.get("error", "The experiment did not finish"))
        _finish(self.study)
        render_study_report(self.study)
        answer = self.study.status()["documents"]["synthesis"]["answers"][0]
        text = answer["answer"]
        if self.demo:
            metrics = self._sealed_metrics(accepted)
            if len(metrics) >= 2 and metrics[-2]["label"] == "终评 · 基线":
                text = (f"在 3 篇独立终评论文上，选中策略为 {metrics[-1]['score']:.2%}，"
                        f"随机基线为 {metrics[-2]['score']:.2%}。仅适用于这组离线数据。\n\n" + text)
        self.store.publish("research.complete", "研究已完成，证据与草稿可查看", patch=dict(
            status="complete", work="done", stage="complete", role="", decision=None,
            verdict=answer["verdict"], answer=text, report="reports/study-report.html",
            draft="reports/manuscript.md", paused=False, safe_paused=False))

    def advance(self):
        """Dispatch only work durably authorized by the current project state."""
        state = self.store.snapshot()
        if state["status"] != "running":
            return
        self.checkpoint()
        self._increase(state)
        if self.team_mode and not self.demo and state["work"] == "reading":
            try:
                self.router.preflight_members(state["team"]["members"])
            except ValueError as exc:
                self.store.publish("team.unavailable", "所选模型尚不可用，未发出请求", patch=dict(
                    status="waiting", work="team", role="PI", decision=setup_decision(f"{exc}。")))
                return
        if state["work"] == "lab":
            from .workspace_lab import advance
            advance(self, state)
        elif state["work"] == "plan":
            self._plan()
        elif state["work"] == "execute":
            self._execute(state)
        else:
            self.panel.advance(state)

    def run(self):
        try:
            while not self.closed.is_set():
                state = self.store.snapshot()
                if state["status"] == "running":
                    self.advance()
                elif state["status"] == "waiting":
                    self.closed.wait(0.2)
                else:
                    return
        except Exception as error:
            if self.store.snapshot()["status"] != "stopped":
                print(f"Workspace blocked: {error}", file=sys.stderr)
                patch = dict(status="blocked", role="", active_member=None, decision=None)
                if lab := self.store.snapshot().get("lab"):
                    patch["lab"] = dict(lab, phase="blocked", reason="请检查本地记录、预算和执行环境。未自动重试。")
                self.store.publish("research.blocked", "研究已暂停，请在本机终端检查错误和证据。", patch=patch)


def serve_project(args):
    from .workspace_server import serve
    from .paper_workflow import PaperDesk

    root = args.directory
    if root.is_symlink() or (not args.resume and root.exists() and any(root.iterdir())):
        raise ValueError("Choose a fresh directory or --resume a project")
    if args.resume and (args.max_usd is not None or args.holdback_usd is not None):
        raise ValueError("A resume keeps its existing budget")
    if args.resume and not root.is_dir():
        raise ValueError("Missing workspace")
    if args.discover:
        if not args.topic or args.arxiv_query is not None or args.limit is not None:
            raise ValueError("Use --discover with --topic and no --arxiv-query or --limit")
    elif args.agent_calls is not None:
        raise ValueError("--agent-calls requires --discover")
    elif bool(args.topic) != bool(args.arxiv_query) or (args.limit is not None and not args.topic):
        raise ValueError("Use --topic with --arxiv-query and optionally --limit")
    root.mkdir(parents=True, exist_ok=True)
    with _lock(root):
        try:
            brief = args.brief
            if args.topic:
                if not args.models or not args.max_usd:
                    raise ValueError("Supply --models and --max-usd for a new topic")
                if args.discover:
                    from .discovery import topic_brief
                    brief = topic_brief(root / "inputs", args.topic, args.agent_calls or 12)
                else:
                    from .retrieval import make_brief
                    brief = make_brief(root / "inputs", args.topic, query=args.arxiv_query,
                                       limit=args.limit if args.limit is not None else 5)
            team = _load(Path(args.team)) if isinstance(args.team, str) else args.team
            if args.discover and team is None:
                team = True
            if isinstance(args.team, str) and not isinstance(team, dict):
                raise ValueError("Expected a team configuration object")
            project = Project(root, demo=args.demo, brief=brief, ideas=args.ideas, team=team,
                              models=_load(args.models) if args.models else None,
                              cap=micros(args.max_usd) if args.max_usd is not None else None,
                              holdback=micros(args.holdback_usd or "0"), allow_execution=args.allow_execution,
                              discovery=args.discover)
            current = project.store.snapshot()
            gate = current.get("decision") or {}
            if (gate.get("kind") == "execution" and not project.demo
                    and args.allow_execution != any(x["id"] == "execute" for x in gate["actions"])):
                project._plan()  # Rebind the available actions to this process's execution permission.
            with serve(project.store, port=args.port, apply=transition, enrich=project.enrich,
                       reports=project.reports, paper=PaperDesk(project)) as server:
                print(server.url, flush=True)
                threading.Thread(target=project.run, daemon=True).start()
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
        except sqlite3.Error as exc:
            raise RuntimeError("Workspace storage unavailable") from exc
    return 0
