"""Exercise durable PI decisions and the real offline evaluator across process boundaries."""

from uuid import uuid4

import pytest

from agentic_research.budget import BudgetExceeded
from agentic_research.core import _load
from agentic_research.model_router import ModelRouter
from agentic_research.taste import TasteDriver, taste_inputs
from agentic_research.workspace import Project
from agentic_research.workspace_decisions import transition
from agentic_research.workspace_demo import proposals


def command(project, action, **fields):
    current = project.store.snapshot()["decision"]
    body = dict(id=uuid4().hex, action=action, decision_id=current["id"], **fields)
    receipt = project.store.command(body, transition)
    assert project.store.command(body, transition) == receipt
    return body


def review(project):
    project.advance()
    assert project.store.snapshot()["reading"]
    project.advance()
    state = project.store.snapshot()
    assert state["status"] == "waiting" and len(state["ballots"]) == 3
    assert state["suggested"] is None
    return state


def test_pi_choice_is_the_actual_objective_and_approval_survives_restart(tmp_path):
    project = Project(tmp_path, demo=True, delay=0)
    original = review(project)
    command(project, "revise", choice="RQ2", reason="Alternative test to discuss")
    assert project.store.snapshot()["cards"] == original["cards"]
    old = command(project, "supplement", reason="What about negative results?")
    project = Project(tmp_path, delay=0)
    project.advance()
    extra = project.store.snapshot()
    assert extra["supplement"] and extra["ballots"] == original["ballots"]
    assert project.budget.summary()["requests"] == 6
    with pytest.raises(ValueError, match="no longer current"):
        project.store.command({**old, "id": "stale"}, transition)
    command(project, "select", choice="RQ3", reason="Keep informative failures")
    project.advance()
    plan = project.store.snapshot()
    assert plan["decision"]["kind"] == "execution"
    assert project.study.status()["status"] == "planned"
    assert not list(project.study.directory.glob("experiments/*/run"))
    assert not project.reports()
    command(project, "execute")
    resumed = Project(tmp_path, delay=0)
    resumed.advance()
    state = resumed.enrich(resumed.store.snapshot())
    assert state["status"] == "complete" and state["cycles"] == 4
    assert state["metrics"][-1]["label"] == "终评 · 选中策略"
    assert state["approval"] == plan["decision"]["design_digest"]
    files = resumed.reports()
    assert _load(files["agenda/decision.json"])["selected"] == "RQ3"
    assert "informative" in files["manuscript.md"].read_text(encoding="utf8")
    assert "state.json" not in files
    assert not any("request" in path for path in files)
    assert resumed.study.audit()["ok"]
    assert sum(row["spent"] for row in state["budget"]["breakdown"]) == state["budget"]["spent"]
    again = Project(tmp_path, delay=0)
    again.advance()
    assert again.store.snapshot()["seq"] == state["seq"]
    assert again.budget.summary()["requests"] == state["budget"]["requests"]


def test_denied_request_can_be_resumed_once_after_increase(tmp_path, monkeypatch):
    project = Project(tmp_path, demo=True, cap=100_000, delay=0)
    project.advance()
    # Simulate shutdown while the panel waits for funding, before any proposal is dispatched.
    def interrupt(_):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr("agentic_research.workspace.time.sleep", interrupt)
        with pytest.raises(KeyboardInterrupt):
            project.advance()
    restored = Project(tmp_path, delay=0)
    assert restored.store.snapshot()["decision"]["kind"] == "budget"
    assert restored.budget.summary()["requests"] == 1
    command(restored, "increase", amount="1.23")
    restored = Project(tmp_path, delay=0)
    restored.advance()
    assert restored.budget.summary()["cap"] == 1_330_000
    assert restored.budget.summary()["requests"] == 5
    assert restored.store.snapshot()["decision"]["kind"] == "review"


def test_uncertain_review_is_never_sent_again(tmp_path, monkeypatch):
    project = Project(tmp_path, demo=True, delay=0)
    def interrupt(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(project.router, "respond", interrupt)
    with pytest.raises(KeyboardInterrupt):
        project.advance()
    with pytest.raises(ValueError, match="Unsettled"):
        Project(tmp_path, delay=0).advance()


def test_versioned_blind_review_and_per_request_supplement_limit(tmp_path, monkeypatch):
    judges = []

    def respond(self, role, payload, *, index=None, max_micros=None):
        if role == "agenda":
            return proposals()
        if role == "judge":
            judges.append(index)
            assert not any("id" in c or "source_ids" in c for c in payload["cards"].values())
            return dict(ranking=list("ABC"), fund=["A"], objection="Check bias", test="Try holdout")
        assert role == "literature"
        if "focus" in payload:
            assert max_micros == 2_000_000
            raise BudgetExceeded("Over single-call ceiling", increasable=False)
        return TasteDriver("good_bno").respond(role, payload)

    monkeypatch.setattr(ModelRouter, "_respond", respond)
    models = dict(default="local", profiles={"local": dict(
        provider="compatible", model="mock", base_url="http://127.0.0.1:11434/v1",
        input_per_million=0, output_per_million=0, max_output_tokens=512)})
    project = Project(tmp_path, brief=taste_inputs()[0], models=models, cap=3_000_000)
    first = review(project)
    command(project, "supplement", reason="Find contrary evidence")
    project.advance()
    assert project.store.snapshot()["decision"]["kind"] == "review"
    new_question = "Can a different selection policy identify more useful failures?"
    command(project, "revise", choice="RQ1", reason=new_question)
    assert not project.store.snapshot()["ballots"]
    project = Project(tmp_path, models=models)
    project.advance()
    state = project.store.snapshot()
    assert state["revision"] == 2 and state["cards"][0]["question"] == new_question
    assert state["history"][-1]["ballots"] == first["ballots"]
    assert _load(project.study.directory / "review/v1/cards.json") == first["cards"]
    assert judges == [1, 2, 3] * 2
    command(project, "stop")
    project.advance()
    assert project.store.snapshot()["status"] == "stopped"
