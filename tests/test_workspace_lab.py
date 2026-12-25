"""End-to-end PI transitions with offline responses and a counted measurement double."""

from uuid import uuid4

import pytest

from agentic_research import lab_protocol, workspace_lab
from agentic_research.launcher import _brief
from agentic_research.llm import ChatDriver
from agentic_research.workspace import Project
from agentic_research.workspace_decisions import review_decision, transition


ROUTES = dict(default="main", profiles=dict(main=dict(
    provider="compatible", model="reader", base_url="http://localhost:1234/v1",
    input_per_million=1, output_per_million=1, max_output_tokens=2000)))
SOURCE = ("def slopes(xy, xx, wxy, wxx): return xy/xx, wxy/wxx\n"
          "def effect(plus, minus, step): return (plus-minus)/(2*step)")


def command(project, action, **kwargs):
    state = project.store.snapshot()
    if action == "pilot":
        kwargs.setdefault("analysis_mode", "full")
    body = dict(id=uuid4().hex, action=action, decision_id=state["decision"]["id"], **kwargs)
    receipt = project.store.command(body, transition)
    assert project.store.command(body, transition) == receipt
    return body


def resume(project):
    return Project(project.root, models=ROUTES, credentials={"main": ""})


@pytest.fixture
def lab(tmp_path, monkeypatch):
    log = dict(valid=True, runs=[], calls=[], corrupt=0)

    def measure(lab, selection, emit):
        log["runs"].append(lab["config"]["epsilon"])
        emit("zero", completed=0, total=5)
        if selection and log.get("interrupt"):
            raise TimeoutError()
        summary = dict(n=64, eligible=8, stability=0.2, accuracy=0.8, valid=log["valid"], warnings=[],
                       stability_limit=0.25, reduction=0.3, verdict="not_supported" if selection else "pilot")
        return dict(summary=summary, selection=selection or dict(split="split", digest="fit", features=[3],
                                                                 metadata={}), data=[])

    def respond(driver, system, request):
        assert "experiment schema" in system
        role, data = request["role"], request["payload"]
        assert data["selected_card"]["id"] == "RQ3"
        assert "research_strategy" in data
        log["calls"].append(role)
        driver.usage.update(requests=1, prompt_tokens=100, completion_tokens=20, reported_requests=1)
        if role == "design":
            assert data["references"] == {"p3": {"notes": ["note"]}}
            return dict(applicable=True, hypothesis="H", method="M", controls="C", limits="L",
                        epsilon=.10, n_per_group=16)
        if role == "implement":
            if log["corrupt"]:
                log["corrupt"] -= 1
                return dict(source="import os")
            return dict(source=SOURCE)
        if role == "review":
            assert "reduction" not in data["diagnostics"]
            return dict(analysis="D", next_step="N", next_epsilon=data["config"]["epsilon"]/2)
        assert role == "synthesis" and data["measurements"]["verdict"] == "not_supported"
        return dict(finding="F", limitations="L", next_step="N")

    monkeypatch.setattr(lab_protocol, "available", lambda: True)
    monkeypatch.setattr(workspace_lab, "_measure", measure)
    monkeypatch.setattr(ChatDriver, "complete_json", respond)
    brief = _brief(tmp_path / "inputs", dict(topic="probe slopes", discovery=True))
    project = Project(tmp_path / "live", brief=brief, discovery=True, team=True, models=ROUTES,
                      credentials={"main": ""}, cap=2_000_000)
    command(project, "launch", team=project.store.snapshot()["team"], team_version=1)
    cards = [dict(id="RQ3", question="First letter?", source_ids=["p3"])]
    project.panel._save("v1/cards", cards)
    project.panel._save("v1/panel", dict(ballots=[]))
    project.panel._save("discovery/context", dict(papers=dict(p3=dict(notes=["note"]))))
    project.store.publish("review.completed", "ready", patch=dict(
        status="waiting", cards=cards, work="review", stage="review", discovery=dict(phase="ready"),
        decision=review_decision(False, None, team=True)))
    command(project, "select", choice="RQ3", experiment=True)
    return project, log


def test_approval_iteration_and_one_shot_holdout(lab):
    project, log = lab
    project.advance()
    project.advance()
    state = project.store.snapshot()
    assert state["status"] == "waiting" and state["lab"]["code"] == SOURCE
    assert not log["runs"]
    with pytest.raises(ValueError, match="稳定性"):
        command(project, "pilot", analysis_mode=None)
    stale = command(project, "pilot")
    project.advance()
    project = resume(project)
    project.advance()
    with pytest.raises(ValueError):
        project.store.command(dict(stale, id="new"), transition)
    with pytest.raises(ValueError, match="首次试跑"):
        command(project, "iterate", analysis_mode="joint")
    command(project, "iterate")
    project.advance()
    project.advance()
    command(project, "seal")
    project = resume(project)
    project.advance()
    assert project.store.snapshot()["lab"]["phase"] == "analysis"
    project = resume(project)
    project.advance()
    command(project, "finish")
    project.advance()
    state = project.store.snapshot()
    assert state["status"] == "complete" and state["verdict"] == "not_supported"
    assert state["lab"]["config"]["analysis_mode"] == "full"
    assert log["runs"] == [.10, .05, .05]
    assert log["calls"] == ["design", "implement", "review", "review", "synthesis"]
    assert project.budget.summary()["spent"] == 600
    assert project.study.status()["used"]["agent_calls"] == 5
    assert project.study.audit()["ok"]
    assert set(project.reports()) == {f"review/lab/{name}.json" for name in
                                      ["pilot-1", "pilot-2", "final-started", "final", "report"]}
    project.reports()["review/lab/final.json"].write_text("{}")
    assert "review/lab/final.json" not in project.reports()
    with pytest.raises(ValueError, match="evidence changed"):
        resume(project)


def test_interrupted_holdout_never_replays(lab):
    project, log = lab
    project.advance()
    command(project, "pilot")
    project.advance()
    project.advance()
    command(project, "seal")
    log["interrupt"] = True
    with pytest.raises(TimeoutError):
        project.advance()
    with pytest.raises(ValueError, match="replay"):
        resume(project).advance()
    assert log["runs"] == [.10, .10]
    assert "review/lab/final.json" not in project.reports()


def test_unstable_pilot_and_bounded_iterations(lab):
    project, log = lab
    log.update(valid=False, corrupt=1)
    project.advance()
    assert log["calls"].count("implement") == 2
    for i in range(2):  # The repair consumed one slot and synthesis has a protected slot.
        command(project, "iterate" if i else "pilot")
        project.advance()
        project.advance()
        with pytest.raises(ValueError):
            command(project, "seal")
    with pytest.raises(ValueError):
        command(project, "iterate")
    command(project, "stop")
    assert resume(project).store.snapshot()["status"] == "stopped"
    assert len(log["runs"]) == 2


def test_invalid_program_cannot_dispatch(lab):
    project, log = lab
    log.update(corrupt=2)
    project.advance()
    with pytest.raises(ValueError):
        command(project, "pilot")
    assert not log["runs"]


def test_redesign_and_approved_config_binding(lab):
    project, log = lab
    project.advance()
    command(project, "redesign", reason="Revise the analysis")
    project.advance()
    command(project, "pilot")
    state = project.store.snapshot()["lab"]
    state["config"]["epsilon"] = 0.22
    project.store.publish("changed", "changed", patch=dict(lab=state))
    with pytest.raises(ValueError, match="approval"):
        project.advance()
    assert log["runs"] == []
