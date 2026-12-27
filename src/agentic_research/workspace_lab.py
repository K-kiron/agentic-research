"""Shared experiment lifecycle. Adapters own their protocol, computation and PI options."""

import hashlib
import json

from .core import _hash, _load, _lock
from .workspace_decisions import decision
from .workspace_team import assigned


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def adapter(lab):
    # The original local intervention studies predate the kind field.
    if lab.get("kind", "sae") == "sae":
        from . import sae_lab
        return sae_lab
    if lab["kind"] == "isolated":
        from . import isolated_lab
        return isolated_lab
    if lab["kind"] == "configured":
        from . import configured_lab
        return configured_lab
    if lab["kind"] == "hub":
        from . import hub_lab
        return hub_lab
    raise ValueError("Unknown experiment type")


def options(state):
    result = dict(isolated_available=True)
    if "discovery" in state:
        from .lab_protocol import available
        result["experiment_available"] = available()
    return result


def initial(state, card, choice):
    if state["demo"] or "team" not in state:
        raise ValueError("实验需要正式研究团队")
    kind = "sae" if choice is True else choice
    return dict(adapter({"kind": kind}).initial(state, card), kind=kind)


def lab_transition(state, body, row):
    if state["decision"]["binding"] != digest(state["lab"]):
        raise ValueError("实验条件已变化，请刷新")
    return adapter(state["lab"]).transition(state, body, row)


def reports(study, lab):
    artifacts = _load(study.state_path)["artifacts"]
    return {key: study._path(key) for key in adapter(lab).files(lab)
            if key in artifacts and _hash(study._path(key)) == artifacts[key]}


def advance(project, state):
    adapter(state["lab"]).Session(project, state).advance()


class Lab:
    task: str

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
        payload = dict(experiment_task=key, instructions=instructions, protocol=self.task,
                       selected_card=self.card, **data)
        return self.panel._call("lab/" + key, role, payload, member=assigned(self.state, role))

    def _remaining(self):
        return self.study.state["budget"]["agent_calls"] - self.study.state["used"]["agent_calls"]

    def _publish(self, kind, message, **patch):
        self.lab["files"] = [dict(name=label, url="reports/" + path) for path, label in adapter(self.lab).files(self.lab).items()]
        if patch.get("decision"):
            patch["decision"]["binding"] = digest(self.lab)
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
                "select", "redesign", "provision", "pilot", "iterate", "seal"}]
            if self.pi[0].get("question") != self.card["question"] or self.card["question"] != self.lab["question"]:
                raise ValueError("Question changed")
            reviews = [b for b in ballots if b["ranking"][0] == self.card["id"]]
            if self.study.state["status"] == "ready":
                self.study.state.update(status="lab_active")
            self.panel._save("lab/selection", dict(card=self.card, decision=self.pi[0], reviews=reviews))
            phase = self.lab["phase"]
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
            return self.step(phase, reviews)
