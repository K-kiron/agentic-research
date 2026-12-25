"""Durable literature and panel rounds before committing a PI-approved Study."""

from .agenda import PROPOSE, _ballot, accepted_questions, judge_packets, tally, validate_cards
from .budget import BudgetExceeded
from .core import _json, _load, _lock
from .research_contracts import STAGE_INSTRUCTIONS, validate_stage
from .workspace_decisions import review_decision


class Panel:
    """Resume only completed requests and those explicitly denied before dispatch."""

    def __init__(self, project):
        self.project = project
        self.study = project.study
        self.store = project.store

    def _read(self, name):
        path = f"review/{name}.json"
        if path in self.study.state["artifacts"]:
            return _load(self.study._path(path))
        return None

    def _save(self, name, value):
        existing = self._read(name)
        if existing is not None:
            if existing != value:
                raise ValueError("The retained review differs from the requested action")
            return
        data = _json(value)
        if len(data.encode()) > 2_097_152:
            raise ValueError("Panel artifact exceeds 2 MiB")
        self.study._artifact(f"review/{name}.json", data)
        self.study._save()

    def _call(self, key, role, payload, **options):
        if member := options.get("member"):
            from .workspace_team import with_strategy
            payload = with_strategy(payload, member)
        prior = self._read(key + "-request")
        if prior is not None:
            answer = self._read(key + "-response")
            denied = self.store.snapshot().get("undispatched") == key
            if prior != payload or (answer is None and not denied):
                raise ValueError("Unsettled or changed panel request. Inspect the retained evidence.")
            if answer is not None:
                return answer
        self._save(key + "-request", payload)
        answer = self.project.call(role, payload, review_key=key, **options)
        self.study._verify()
        self._save(key + "-response", answer)
        return answer

    def import_review(self, imported):
        with _lock(self.study.directory):
            self.study._start()
            self._save("import/proposals", imported["proposals"])
            self._save("import/arena", imported["arena"])
            self._save("v1/cards", imported["cards"])
            self._save("v1/panel", dict(ballots=[], result=imported["result"], arena=True))
        result = imported["result"]
        ranks = "、".join(f"{row['id']} {row['ranks']}" for row in result["scores"])
        note = f"Arena 各方案对照四篇同行论文的名次（越小越好） · {ranks}。摘录为来源摘要开头。"
        self.store.publish("review.imported", "原提案与盲评记录已导入，等待 PI 选择", patch=dict(
            status="waiting", stage="review", work="review", role="PI", cards=imported["cards"],
            reading=note, suggested=result["selected"], selected=result["selected"],
            decision=review_decision(False, result["selected"], note)))

    def advance(self, state):
        with _lock(self.study.directory):
            self.study._start()
            if self.study.state["status"] != "ready":
                raise ValueError("Expected an unplanned study")
            self.sources = self.study._sources()
            self.packet = dict(topic=self.study.brief["topic"], as_of=self.study.brief["as_of"],
                               sources=self.sources)
            if state.get("discovery", {}).get("phase") == "ready":
                self.packet["discovery"] = self._read("discovery/context")
            if state["work"] in {"reading", "supplement"}:
                return self._reading(state)
            self._review(state)

    def _prior_reading(self, state):
        return self._read("reading-response")

    def _reading(self, state):
        extra = state["work"] == "supplement"
        request = dict(self.packet, documents={}, instructions=STAGE_INSTRUCTIONS["literature"])
        if extra:
            supplements = [h for h in state["history"] if h["action"] == "supplement"]
            request.update(focus=supplements[-1]["reason"] or "Find contrary evidence and limits",
                           cards=state["cards"], prior_reading=self._prior_reading(state))
            request["instructions"] += " Revisit the supplied evidence with the PI's focus. Do not invent sources."
        key = f"supplement-{len(supplements)}" if extra else "reading"
        try:
            note = self._call(key, "literature", request, capped=extra)
        except BudgetExceeded as error:
            if not extra or error.increasable or self.project.budget.summary()["unknown"]:
                raise
            message = "补读超出单次或角色额度，未发出请求。"
            self.store.publish("supplement.declined", message, patch=dict(
                stage="review", role="PI", work="review", status="waiting",
                decision=review_decision(state["demo"], state["suggested"], message, team="team" in state)))
            return
        validate_stage("literature", note, {}, self.sources)
        excerpt = "\n".join(f"{w['source_id']} · {w['findings']} {w['limitations']} “{w['quote']}”"
                            for w in note["works"]) or " ".join(note["coverage_limits"])
        if extra:
            self.store.publish("evidence.added", "补读完成，保留原有选票并交还 PI",
                               patch=dict(stage="review", role="PI", work="review", status="waiting",
                                          supplement=excerpt, supplement_key=key,
                                          decision=review_decision(state["demo"], state["suggested"],
                                                                   team="team" in state)))
        else:
            self.store.publish("reading.completed", "已核对首轮引文，开始提出研究问题",
                               patch=dict(reading=excerpt, stage="review", work="review"))

    def _review(self, state):
        config = self.project.config
        prefix = f"v{state['revision']}/"
        cards = state["cards"]
        if not cards:
            request = dict(self.packet, instructions=PROPOSE, constraints=config["limits"],
                           prior_reading=self._read("reading-response"))
            cards = validate_cards(self._call("proposal", "agenda", request), self.sources)
            if not cards:
                self.store.publish("review.abstained", "材料不足，未形成候选问题", patch=dict(
                    status="stopped", work="done", role=""))
                return
            self.store.publish("agenda.proposed", "已形成三个候选问题，开始独立盲评", patch=dict(cards=cards))
        validate_cards({"cards": cards}, self.sources)
        self._save(prefix + "cards", cards)
        ballots = []
        for index, (packet, mapping) in enumerate(judge_packets(cards, config), 1):
            vote = self._call(prefix + f"judge-{index}", "judge", packet, judge=index)
            ballots.append(dict(_ballot(vote, mapping), objection=vote["objection"], test=vote["test"]))
        result = tally(cards, ballots)
        self._save(prefix + "panel", dict(ballots=ballots, result=result))
        suggested = result["selected"]
        self.store.publish("review.completed", "三张选票已锁定，等待 PI 选择研究方向", patch=dict(
            status="waiting", ballots=ballots, suggested=suggested, selected=suggested, role="PI",
            decision=review_decision(state["demo"], suggested)))

    def adopt(self, state):
        """Called under the Study lock, once. Preserve both the recommendation and PI override."""
        prefix = f"v{state['revision']}/"
        panel = self._read(prefix + "panel")
        cards = self._read(prefix + "cards")
        selected = state["selected"]
        if cards != state["cards"] or panel["ballots"] != state["ballots"]:
            raise ValueError("PI review does not match the saved round")
        selection = next(h for h in reversed(state["history"]) if h["action"] == "select")
        reason = f"PI selected {selected} in round {state['revision']}. " + selection["reason"]
        choice = dict(panel["result"], selected=selected, reason=reason)
        records = {"config": self.project.config, "cards": cards, "decision": choice,
                   "pi-history": state["history"]}
        if "team" in state:
            frozen = self._read(prefix + "team")
            if (frozen["team"] != state["team"] or frozen["version"] != state["team_version"]
                    or self._read(prefix + "pool") != state["candidates"]):
                raise ValueError("Team changed after review")
            judges = [m for m in frozen["team"]["members"] if m["role"] == "judge"]
            records["team"] = frozen
            records["pool"] = self._read(prefix + "pool")
            records["ballots"] = panel["ballots"]
            records["config"] = dict(self.project.config, team_version=frozen["version"],
                                     judges=[f"{m['name']} ({m['profile']})" for m in judges])
        if panel.get("arena"):
            records["config"] = dict(self.project.config, imported_arena=True, judges=[])
            records["arena"] = self._read("import/arena")
        else:
            for i in range(1, len(panel["ballots"]) + 1):
                for kind in ("request", "response"):
                    key = f"judge-{i}-{kind}"
                    records[key] = self._read(prefix + key)
        for key, value in records.items():
            self.study._artifact(f"agenda/{key}.json", _json(value))
        rounds = state["revision"]
        if "team" in state:
            self.study.state["agenda_calls"] = sum(
                path.startswith("review/v") and path.endswith("-response.json") and
                ("/judge-" in path or "/author-" in path) for path in self.study.state["artifacts"])
        else:
            self.study.state["agenda_calls"] = 3 * (rounds - 1) if self._read("import/arena") else 1 + 3 * rounds
        self.study._save()
        return accepted_questions(cards, choice, state["topic"])
