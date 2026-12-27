"""Desktop project library. A connection test and the resulting study share one budget."""

from contextlib import ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from threading import Lock, Thread
import uuid
import webbrowser

from .budget import Budget
from .connections import SetupError, make_routes, probe
from .core import _atomic, _load, _lock
from .research_contracts import validate_brief
from .retrieval import make_brief
from .workspace import Project
from .workspace_decisions import micros, transition
from .workspace_server import serve, serve_launcher
from .paper_workflow import PaperDesk
from .workspace_store import ProjectStore


def _public(profiles):
    return [{k: v for k, v in row.items() if k != "key"} for row in profiles]


def _archived(state):
    return state["status"] in {"complete", "blocked", "stopped"}


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise SetupError(f"请填写有效的研究方向或材料（最多 {limit} 字）")
    return value.strip()


def _brief(folder, body):
    topic = _text(body.get("topic"), 2000)
    calls = body.get("agent_calls", 6)
    if type(calls) is not int or not 6 <= calls <= 16:
        raise SetupError("实验阶段模型调用上限须为 6 至 16 次")
    source = body.get("source")
    if body.get("discovery") is True:
        if source is not None or body.get("query"):
            raise SetupError("自主检索模式只需研究方向")
        today = datetime.now(timezone.utc).date().isoformat()
        folder.mkdir()
        _atomic(folder / "brief.json", dict(version=1, name=topic[:80], topic=topic, as_of=today,
                                           sources=[], budget={"agent_calls": calls}))
        return folder / "brief.json"
    if source is None:
        query = _text(body.get("query") or topic, 1024)
        limit = body.get("limit", 5)
        if type(limit) is not int or not 1 <= limit <= 20:
            raise SetupError("请选择 1 至 20 篇摘要")
        try:
            path = make_brief(folder, topic, query=query, limit=limit)
            if calls != 6:
                _atomic(path, validate_brief(dict(_load(path), budget={"agent_calls": calls})))
            return path
        except ValueError:
            raise SetupError("未能获取 arXiv 摘要，请调整检索式、检查网络或粘贴材料。") from None
    if not isinstance(source, dict):
        raise SetupError("请填写来源与正文")
    today = datetime.now(timezone.utc).date().isoformat()
    entry = dict(id="local", title=_text(source.get("title"), 500), url=_text(source.get("url"), 2048),
                 published=None, accessed=today, path="source.txt")
    try:
        brief = validate_brief(dict(version=1, name=topic[:80], topic=topic, as_of=today, sources=[entry],
                                    budget={"agent_calls": calls}))
    except ValueError:
        raise SetupError("请填写包含 http 或 https 的有效资料来源网址。") from None
    folder.mkdir()
    (folder / "source.txt").write_text(_text(source.get("text"), 40000), encoding="utf-8")
    _atomic(folder / "brief.json", brief)
    return folder / "brief.json"


def _execution(state):
    item = state.get("decision") or {}
    return (not state["demo"] and state["status"] == "waiting" and item.get("kind") == "execution"
            and not any(a["id"] == "execute" for a in item["actions"]))


def _authorize(project, expected):
    # The launcher has a different capability URL and CSRF token from the project.
    # The original PI decision is replaced atomically. Selecting it is still a separate action.
    def grant(state, body):
        if not _execution(state) or state["decision"]["id"] != expected:
            raise SetupError("实验设计已变更，请重新查看")
        gate = dict(state["decision"], id=uuid.uuid4().hex,
                    summary="已开放本机执行。确认设计与程序后，需再次批准才能执行。",
                    actions=[dict(id="execute", label="批准并执行"), *state["decision"]["actions"]])
        return "design.enabled", "PI 已开放本机执行，等待批准实验", {"decision": gate}

    if project.allow_execution:
        raise SetupError("当前设计已授权，请查看 PI 收件箱。")
    project.allow_execution = True
    try:
        project.store.command(dict(id=uuid.uuid4().hex, action="enable", decision_id=expected), grant)
    except Exception:
        project.allow_execution = False
        raise


class Library:
    """One private library per desktop session, with serialized setup mutations."""

    def __init__(self, directory, *, presets=(), sample=None):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.pending = self.root / "draft.json"
        self.lock = Lock()
        self.revision = 0
        self.sessions = {}
        self.presets = _public(presets)
        self.sample = sample
        self.stack = ExitStack()
        self.draft = None
        self.damaged = False

    def __enter__(self):
        with ExitStack() as startup:
            startup.enter_context(_lock(self.root))
            if self.pending.is_file():
                try:
                    directory = self._directory(_load(self.pending))
                    if not (directory / "profiles.json").exists():
                        self.draft = Budget.open(directory)
                        self.draft.recover()
                        self.damaged = (directory / "project.sqlite3").exists()
                except (OSError, ValueError, sqlite3.Error):
                    self.damaged = True
            self.stack = startup.pop_all()
        return self

    def __exit__(self, *args):
        with self.lock:
            self.stack.close()
            self.sessions.clear()

    def _directory(self, name):
        if not isinstance(name, str) or not re.fullmatch(r"[a-f0-9]{32}", name):
            raise SetupError("无效的项目编号")
        folder = self.root / name
        if folder.is_symlink() or folder.resolve().parent != self.root:
            raise SetupError("无效的项目目录")
        return folder

    def _summary(self):
        return dict(revision=self.revision, budget=self.draft.summary() if self.draft else None,
                    damaged=self.damaged)

    def snapshot(self):
        with self.lock:
            projects = []
            for path in sorted(self.root.glob("*/profiles.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                try:
                    pid = path.parent.name
                    folder = self._directory(pid)
                    state = ProjectStore(folder).snapshot()
                    budget = Budget.open(folder).summary()
                    can_enable = _execution(state)
                    projects.append(dict(id=pid, topic=state["topic"], status=state["status"],
                                         profiles=_public(_load(path)), cap=budget["cap"], holdback=budget["holdback"],
                                         demo=state["demo"], active=pid in self.sessions, archived=_archived(state),
                                         execution=can_enable,
                                         execution_id=state["decision"]["id"] if can_enable else None))
                except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
                    continue
            return dict(self._summary(), projects=projects, presets=self.presets, sample=self.sample)

    def _budget(self, body):
        if self.damaged:
            raise SetupError("上次创建未完成，请核对历史账本并另建项目。")
        try:
            cap, hold = micros(body.get("cap")), micros(body.get("holdback"))
        except ValueError:
            raise SetupError("请填写有效的美元金额，最多六位小数") from None
        if cap <= hold:
            raise SetupError("总预算必须高于写作预留")
        if self.draft is None:
            folder = self._directory(uuid.uuid4().hex)
            self.draft = Budget(folder, cap=cap, holdback=hold)
            _atomic(self.pending, folder.name)
        else:
            try:
                self.draft.set_draft_limits(cap, hold)
            except ValueError as exc:
                raise SetupError(str(exc)) from None
        return self.draft

    def _open(self, folder, *, profiles=None, grant=None, archived=False, **kwargs):
        with ExitStack() as resources:
            if profiles is not None:
                folder.mkdir(exist_ok=True)
            resources.enter_context(_lock(folder))
            project = Project(folder, **kwargs)
            if archived and not _archived(project.store.snapshot()):
                raise SetupError("项目仍在运行，请重新打开。")
            if profiles is not None:
                _atomic(folder / "profiles.json", _public(profiles))
            elif grant:
                _authorize(project, grant)
            elif not project.demo:
                # An authorization cannot survive the process that received it.
                gate = project.store.snapshot().get("decision") or {}
                if gate.get("kind") == "execution" and any(a["id"] == "execute" for a in gate["actions"]):
                    project._plan()
            secrets = [key for key in (kwargs.get("credentials") or {}).values() if key]

            def apply(state, body):
                if archived or project.closed.is_set():
                    raise ValueError("此项目已关闭")
                if secrets:
                    encoded = json.dumps(body, ensure_ascii=False)
                    if any(key in encoded for key in secrets):
                        raise ValueError("请勿在成员配置和 PI 意见中填写密钥。")
                return transition(state, body)

            server = resources.enter_context(serve(project.store, port=0, apply=apply,
                                                   enrich=project.enrich, reports=project.reports,
                                                   paper=PaperDesk(project, archived=archived)))
            Thread(target=server.serve_forever, args=(0.1,), daemon=True).start()
            worker = Thread(target=project.run, daemon=True)
            if not archived:
                worker.start()
                resources.callback(worker.join, 2)
            resources.callback(server.shutdown)
            resources.callback(project.closed.set)
            self.sessions[folder.name] = (project, server.url)
            self.stack.enter_context(resources.pop_all())
            return server.url

    def _create(self, body):
        profiles = body.get("profiles")
        routes, keys = make_routes(profiles)
        inputs = json.dumps({k: body.get(k) for k in ("topic", "source", "query")}, ensure_ascii=False)
        if any(key and key in inputs for key in keys.values()):
            raise SetupError("研究材料中包含密钥，请移除后再提交")
        budget = self._budget(body)
        folder = budget.path.parent
        with TemporaryDirectory() as temp:
            brief = _brief(Path(temp) / "inputs", body)
            metadata = brief.with_name("retrieval.json")
            if metadata.exists():
                (folder / "inputs").mkdir(exist_ok=True)
                _atomic(folder / "inputs/retrieval.json", _load(metadata))
            totals = budget.summary()
            self.damaged = True
            url = self._open(folder, profiles=profiles, brief=brief, models=routes, credentials=keys,
                             discovery=body.get("discovery") is True,
                             team=True, cap=totals["cap"], holdback=totals["holdback"])
            self.damaged = False
        self.draft = None
        self.pending.unlink(missing_ok=True)
        return dict(url=url + "#team")

    def _resume(self, body):
        pid = body.get("id")
        folder = self._directory(pid)
        grant = None
        if body.get("allow_execution") is True:
            grant = body.get("execution_id")
            if not isinstance(grant, str) or not grant:
                raise SetupError("请先查看当前实验设计")
        if pid in self.sessions:
            project, url = self.sessions[pid]
            if grant:
                _authorize(project, grant)
        else:
            saved = _load(folder / "profiles.json")
            options = {}
            if saved and _archived(ProjectStore(folder).snapshot()):
                routes, _ = make_routes(saved, archived=True)
                options = dict(models=routes, archived=True)
            elif saved:
                profiles = body.get("profiles")
                routes, keys = make_routes(profiles)
                if _public(profiles) != saved:
                    raise SetupError("请使用原项目的模型和价格")
                options = dict(models=routes, credentials=keys)
            url = self._open(folder, grant=grant, **options)
        return dict(url=url + ("#pi" if grant else ""))

    def command(self, body):
        # Never send a key-bearing request through ProjectStore.command or its durable receipts.
        with self.lock:
            if (not isinstance(body, dict) or type(body.get("revision")) is not int
                    or body["revision"] != self.revision):
                return dict(self._summary(), error="开题页已更新，请刷新。未重复发起请求。")
            self.revision += 1
            try:
                match body.get("action"):
                    case "test":
                        result = probe(body.get("profile"), self._budget(body))
                    case "create":
                        result = self._create(body)
                    case "demo":
                        url = self._open(self._directory(uuid.uuid4().hex), profiles=[], demo=True, team=True)
                        result = dict(url=url + "#team")
                    case "resume":
                        result = self._resume(body)
                    case "reset":
                        self.pending.unlink(missing_ok=True)
                        self.draft = None
                        self.damaged = False
                        result = dict(ok=True)
                    case _:
                        raise SetupError("未知操作")
            except SetupError as exc:
                result = dict(error=str(exc))
            except ValueError:
                result = dict(error="请检查配置、资料及原项目记录。")
            except (RuntimeError, OSError, sqlite3.Error, KeyError, TypeError, OverflowError):
                result = dict(error="项目无法打开，请检查目录、项目状态及是否已在其他窗口运行。")
            return dict(self._summary(), **result)


def _in_flight(state):
    return state["status"] == "running" or (state.get("decision") or {}).get("kind") == "budget"


def main():
    """Double-click entry for installed desktop environments with Tk and a browser."""
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    path = Path.home() / "Xunzheng"
    try:
        with Library(path) as library, serve_launcher(library) as server:
            Thread(target=server.serve_forever, args=(0.1,), daemon=True).start()

            def show():
                webbrowser.open(server.url)

            def close():
                if not library.lock.acquire(blocking=False):
                    messagebox.showinfo("寻证号", "正在连接或建立项目，请稍后再关闭。")
                    return
                try:
                    if any(_in_flight(p.store.snapshot()) for p, _ in library.sessions.values()):
                        messagebox.showinfo("寻证号", "请处理待追加的预算，等到选题、设计审批或研究结束后再退出。")
                        return
                    root.destroy()
                finally:
                    library.lock.release()

            root.title("寻证号 · 本地工作台")
            root.configure(bg="#064859")
            root.protocol("WM_DELETE_WINDOW", close)
            tk.Label(root, text="寻证号   /   研究工作台", bg="#064859", fg="white",
                     font=("Microsoft YaHei", 15, "bold")).pack(padx=32, pady=(22, 8))
            tk.Button(root, text="打开寻证号", command=show, bg="#ffdb82", fg="#172d46",
                      font=("Microsoft YaHei", 12, "bold")).pack(fill="x", padx=24, pady=8)
            tk.Label(root, text="关闭窗口将退出服务并清除会话密钥。\n项目保存在 " + str(path),
                     bg="#064859", fg="#dbffff").pack(padx=16, pady=(2, 16))
            root.deiconify()
            root.after(100, show)
            try:
                root.mainloop()
            finally:
                server.shutdown()
    except (OSError, RuntimeError, ValueError, sqlite3.Error):
        messagebox.showerror("寻证号", "无法打开项目目录，请查看是否已有寻证号窗口，或检查本机目录。")
