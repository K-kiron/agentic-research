"""PI-gated intervention runs on an existing literature project."""

from . import lab_protocol as protocol
from .core import _hash, _load, _lock
from .workspace_decisions import decision
from .workspace_team import assigned


def initial(state, card):
    if (state["demo"] or "team" not in state or state.get("discovery", {}).get("phase") != "ready"
            or not protocol.available()):
        raise ValueError("请先准备实验依赖、权重和检索证据")
    return dict(phase="design", question=card["question"], model=protocol.MODEL,
                iteration=1, version=1, attempts=[])


def _contract(lab):
    return {key: lab[key] for key in ("question", "model", "plan", "config", "code", "version")}


def lab_transition(state, action, row, mode):
    lab = dict(state["lab"], progress=None)
    patch = dict(lab=lab)
    if state["decision"]["binding"] != protocol.digest(state["lab"]):
        raise ValueError("实验条件已变化，请刷新")
    if action == "pilot":
        if mode not in ("full", "joint"):
            raise ValueError("请在首次试跑前确认主指标和稳定性判据")
        lab.update(config=dict(lab["config"], analysis_mode=mode))
        lab.update(digest=protocol.digest(_contract(lab)))
    elif mode is not None:
        raise ValueError("仅首次试跑可以设置分析方法")
    if action == "redesign":
        if lab["attempts"] or lab["version"] >= 3 or not row["reason"]:
            raise ValueError("请在试跑前填写修改意见，最多修改两次")
        patch.update(lab=dict(initial(state, lab), version=lab["version"] + 1))
        return patch, "PI 要求修订实验方案"
    if action == "finish":
        lab.update(phase="archive")
        return patch, "PI 已确认，复核证据完整性后归档"
    if action == "iterate":
        size = lab["attempts"][-1]["review"]["next_epsilon"]
        if len(lab["attempts"]) >= 3 or size in [a["config"]["epsilon"] for a in lab["attempts"]]:
            raise ValueError("不可重复调参")
        lab.update(iteration=lab["iteration"] + 1, config=dict(lab["config"], epsilon=size))
        lab.update(digest=protocol.digest(_contract(lab)))
    if action == "seal":
        attempt = lab["attempts"][-1]
        if not attempt["summary"]["valid"] or attempt["digest"] != lab["digest"]:
            raise ValueError("试跑未通过，不能锁定方案")
        row.update(selection=attempt["selection"])
    elif action not in {"pilot", "iterate"}:
        raise ValueError("未知实验决策")
    row.update(digest=lab["digest"], iteration=lab["iteration"], epsilon=lab["config"]["epsilon"],
               analysis_mode=lab["config"]["analysis_mode"])
    lab.update(phase="final" if action == "seal" else "pilot")
    patch.update(stage="experiment", cycles=lab["iteration"])
    return patch, ("PI 已锁定方案，授权一次留出评估" if action == "seal"
                   else f"PI 批准第 {lab['iteration']} 轮开发集试跑，ε = {row['epsilon']} SD")


def _files(lab):
    names = {f"pilot-{i}": f"试跑 {i} · 开发集记录" for i in range(1, len(lab["attempts"]) + 1)}
    if "result" in lab:
        names.update({"final-started": "锁定方案与代码", "final": "留出集 · 逐条测量"})
    if "analysis" in lab:
        names["report"] = "结果与分析"
    return {f"review/lab/{key}.json": label for key, label in names.items()}


def reports(study, lab):
    artifacts = _load(study.state_path)["artifacts"]
    return {key: study._path(key) for key in _files(lab)
            if key in artifacts and _hash(study._path(key)) == artifacts[key]}


def _measure(lab, selection, emit):
    from . import sae_backend, sae_study
    estimator = protocol.Estimator(lab["code"])
    backend = sae_backend.open_backend(protocol.weight_directory())
    if selection is None:
        return sae_study.pilot(backend, lab["config"], estimator, emit)
    return sae_study.final(backend, lab["config"], estimator, selection, emit)


class Lab:
    def __init__(self, project, state):
        self.project, self.state = project, state
        self.study, self.panel = project.study, project.panel
        self.lab = state["lab"]
        self.version = self.lab["version"]

    def _call(self, key, role, instructions, **data):
        # Charge one Study slot per distinct request, including repairs. The router
        # separately reserves dollars against project, group and member limits.
        calls = self.study.state.setdefault("lab_calls", [])
        if key not in calls:
            if self._remaining() < 1:
                raise ValueError("Study agent-call budget exhausted")
            self.study.state["used"]["agent_calls"] += 1
            calls.append(key)
            self.study._save()
        payload = dict(experiment_task=key, instructions=instructions, protocol=protocol.TASK,
                       selected_card=self.card, **data)
        return self.panel._call("lab/" + key, role, payload, member=assigned(self.state, role))

    def _remaining(self):
        return self.study.state["budget"]["agent_calls"] - self.study.state["used"]["agent_calls"]

    def _publish(self, kind, message, **patch):
        self.lab["files"] = [dict(name=label, url="reports/" + path) for path, label in _files(self.lab).items()]
        if patch.get("decision"):
            patch["decision"]["binding"] = protocol.digest(self.lab)
        self.project.store.publish("lab." + kind, message, patch=dict(lab=self.lab, **patch))

    def _wait(self, title, text, choices):
        item = decision("lab", title, text, dict(choices, stop="搁置"))
        self._publish("decision", title, status="waiting", decision=item, role="PI", active_member=None)

    def advance(self):
        with _lock(self.study.directory):
            self.study._start()
            if self.study.state["status"] not in {"ready", "lab_active", "lab_complete"}:
                raise ValueError("Not a lab study")
            prefix = f"v{self.state['revision']}/"
            self.panel._freeze(self.state)
            cards = self.panel._read(prefix + "cards")
            ballots = self.panel._read(prefix + "panel")["ballots"]
            if cards != self.state["cards"] or ballots != self.state["ballots"]:
                raise ValueError("Selection evidence changed")
            self.card = next(c for c in cards if c["id"] == self.state["selected"])
            self.pi = [r for r in self.state["history"] if r["action"] in {
                "select", "redesign", "pilot", "iterate", "seal"}]
            if self.pi[0].get("question") != self.card["question"] or self.card["question"] != self.lab["question"]:
                raise ValueError("Question changed")
            reviews = [b for b in ballots if b["ranking"][0] == self.card["id"]]
            if self.study.state["status"] == "ready":
                self.study.state.update(status="lab_active")
            self.panel._save("lab/selection", dict(card=self.card, decision=self.pi[0], reviews=reviews))
            phase = self.lab["phase"]
            if phase == "design":
                return self._design(reviews)
            if phase in {"pilot", "final"}:
                return self._execute(phase == "final")
            if phase == "review":
                return self._review()
            if phase == "analysis":
                return self._analyze()
            if phase == "archive":
                report = self.panel._read("lab/report")
                if report["summary"] != self.lab["result"] or report["analysis"] != self.lab["analysis"]:
                    raise ValueError("Report changed")
                self.panel._save("lab/archive", self.state["history"][-1])
                self.study.state.update(status="lab_complete")
                self.study._save()
                self.lab.update(phase="done")
                return self._publish("archived", "实验已归档，保留结果与分析", status="complete",
                                     work="done", stage="complete", role="", verdict=report["summary"]["verdict"],
                                     answer=report["analysis"]["finding"])
            raise ValueError("Unknown experiment phase")

    def _design(self, reviews):
        lab = self.lab
        papers = self.panel._read("discovery/context")["papers"]
        references = {k: papers[k] for k in self.card["source_ids"]}
        try:
            answer = self._call(f"design-{self.version}", "design", protocol.DESIGN, references=references,
                                reviews=reviews, pi_feedback=self.pi, topic=self.state["topic"])
            lab["plan"], lab["config"] = protocol.design(answer)
            self._publish("designed", "实验假设、对照与失败判据已提交")
            for i in (1, 2):
                instructions = protocol.IMPLEMENT
                if i == 2:
                    instructions += " Previous program failed validation. Check syntax, signatures and arithmetic."
                code = self._call(f"code-{self.version}-{i}", "implement", instructions,
                                  plan=lab["plan"], config=lab["config"])
                try:
                    source = protocol.fields(code, "source")["source"]
                    protocol.Estimator(source)
                    break
                except protocol.ProtocolError:
                    if i == 2 or (self._remaining() < 3 and
                                  f"code-{self.version}-2" not in self.study.state["lab_calls"]):
                        raise
                    self._publish("repair", "计算代码未通过校验，退回实验员修订一次")
        except protocol.ProtocolError:
            lab.update(phase="blocked", reason="问题超出当前实验范围，或方案与代码未通过校验。尚未运行。")
            return self._wait("方案需要复核", lab["reason"], self._revisions())
        lab.update(phase="protocol", code=source)
        lab.update(digest=protocol.digest(_contract(lab)))
        self.panel._save(f"lab/protocol-{self.version}", _contract(lab))
        self._wait("核对方案与代码，批准开发集试跑？",
                   f"每组 {lab['config']['n_per_group']} 条，ε = {lab['config']['epsilon']} SD。"
                   "本机加载固定权重，仅运行已校验的算术代码。最多 5 批，不读取留出结果。",
                   {"pilot": "批准试跑", **self._revisions()})

    def _revisions(self):
        # A fresh design requires at least design, implementation, review and analysis.
        return {"redesign": "退回修改"} if self.version < 3 and self._remaining() >= 4 else {}

    def _execute(self, final):
        lab = self.lab
        iteration = lab["iteration"]
        key = "lab/final" if final else f"lab/pilot-{iteration}"
        approved = self.pi[-1]
        expected = "seal" if final else "pilot" if iteration == 1 else "iterate"
        original = self.panel._read(f"lab/protocol-{self.version}")
        contract = _contract(lab)
        mode = next(r["analysis_mode"] for r in self.pi if r["action"] == "pilot")
        permitted = dict(original["config"], epsilon=approved["epsilon"], analysis_mode=mode)
        if (approved["action"] != expected or approved["iteration"] != iteration
                or approved["digest"] != lab["digest"] or lab["digest"] != protocol.digest(contract)
                or approved["analysis_mode"] != mode or dict(original, config=permitted) != contract
                or not 1 <= iteration <= 3):
            raise ValueError("Protocol differs from PI approval")
        selection = None
        if final:
            pilot = self.panel._read(f"lab/pilot-{iteration}")
            selection = pilot["selection"]
            if not pilot["summary"]["valid"] or selection["digest"] != approved["selection"]:
                raise ValueError("Selection differs from approved pilot")
        result = self.panel._read(key)
        marker = dict(approval=approved, protocol=contract, selection=selection)
        if result is None:
            if self.panel._read(key + "-started") is not None:
                raise ValueError("Uncertain measurement. Automatic replay is forbidden.")
            self.project.checkpoint()
            member = assigned(self.state, "implement")
            self._publish("loading", "校验权重并加载 GPT-2 与 SAE", role="implement", active_member=member["id"])
            started = False

            def emit(message, *, completed, total):
                nonlocal started
                self.project.checkpoint()
                if not started:
                    # The first batch callback follows weight and split validation.
                    self.panel._save(key + "-started", marker)
                    started = True
                lab.update(progress=dict(message=message, completed=completed, total=total))
                self._publish("batch", message, role="implement", active_member=member["id"])

            result = _measure(lab, selection, emit)
            if not started:
                raise ValueError("Missing measurement receipt")
            self.study._verify()
            self.panel._save(key, result)
        elif self.panel._read(key + "-started") != marker:
            raise ValueError("Measurement receipt changed")
        if final:
            if selection != result["selection"]:
                raise ValueError("Held-out evaluation changed the selection")
            lab.update(phase="analysis", result=result["summary"], progress=None)
            self._publish("sealed", "留出测量已封存，进入分析", stage="writing", active_member=None)
            return
        if iteration > 1:
            prior = self.panel._read("lab/pilot-1")["selection"]
            if any(result["selection"][k] != prior[k] for k in ("split", "metadata", "features")):
                raise ValueError("Development inputs changed during iteration")
        attempt = {k: lab[k] for k in ("iteration", "code", "config", "digest")}
        attempt.update(summary=result["summary"], selection=result["selection"]["digest"])
        lab["attempts"].append(attempt)
        lab.update(phase="review", progress=None)
        self._publish("pilot", "开发集试跑完成，等待诊断复核", active_member=None)

    def _review(self):
        lab = self.lab
        attempt = lab["attempts"][-1]
        summary = attempt["summary"]
        diagnostics = {k: summary[k] for k in ("n", "eligible", "stability", "accuracy", "valid",
                                                "warnings", "stability_limit")}
        used = [a["config"]["epsilon"] for a in lab["attempts"]]
        answer = self._call(f"review-{lab['iteration']}", "review", protocol.REVIEW, diagnostics=diagnostics,
                            used_sizes=used, config=lab["config"], plan=lab["plan"])
        review = protocol.fields(answer, "analysis", "next_step")
        try:
            size = protocol.number(answer.get("next_epsilon"), 0.01, 0.5)
        except protocol.ProtocolError:
            size = None
        choices = {}
        if size is not None and lab["iteration"] < 3 and size not in used and self._remaining() >= 2:
            review["next_epsilon"] = size
            choices["iterate"] = f"调整至 {size} SD 试跑"
        if summary["valid"]:
            choices["seal"] = "锁定并运行留出集"
        attempt.update(review=review)
        lab.update(phase="lock")
        title = "开发集诊断通过，是否锁定？" if summary["valid"] else "诊断未通过，禁止留出评估"
        self._wait(title, f"{review['analysis']}\n{review['next_step']}\n当前 ε = {used[-1]} SD。"
                   "锁定后仅运行一次，不能再调参。", choices)

    def _analyze(self):
        lab = self.lab
        result = self.panel._read("lab/final")
        sealed = self.panel._read("lab/final-started")
        if (lab["result"] != result["summary"] or sealed["protocol"] != _contract(lab)
                or sealed["approval"] != self.pi[-1]):
            raise ValueError("Sealed evidence changed")
        answer = self._call("analysis", "synthesis", protocol.ANALYZE, plan=lab["plan"],
                            config=lab["config"], measurements=result["summary"])
        lab.update(phase="done", analysis=protocol.fields(answer, "finding", "limitations", "next_step"))
        self.panel._save("lab/report", dict(question=lab["question"], digest=lab["digest"],
                                           attempts=lab["attempts"], summary=lab["result"], analysis=lab["analysis"]))
        self._wait("正式结果已封存，请 PI 复核", lab["analysis"]["finding"], {"finish": "确认归档"})
