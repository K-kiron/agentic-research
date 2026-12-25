"""Exercise the public command protocol, configured model boundary and retained decisions."""

from copy import deepcopy
from uuid import uuid4

import pytest

from agentic_research.core import _load
from agentic_research.llm import ChatDriver
from agentic_research.taste import TasteDriver, taste_inputs
from agentic_research.workspace import Project
from agentic_research.workspace_decisions import transition
from agentic_research.workspace_demo import proposals
from agentic_research.workspace_team import members


def send(project, action, **kwargs):
    state = project.store.snapshot()
    cmd = dict(id=uuid4().hex, action=action, decision_id=state["decision"]["id"],
               team_version=state["team_version"], **kwargs)
    receipt = project.store.command(cmd, transition)
    assert receipt == project.store.command(cmd, transition)
    return cmd


def test_team_review_config_is_versioned_and_never_spends_before_launch(tmp_path):
    p = Project(tmp_path, team=True, demo=True, delay=0)
    p.advance()
    first = p.store.snapshot()
    assert first["decision"]["kind"] == "team"
    team = deepcopy(first["team"])
    author = members(team, "author")[0]
    author.update(name="New author", strategy="Look for null results.", profile="sim-verify")
    saved = send(p, "save_team", team=team)
    with pytest.raises(ValueError, match="no longer current"):
        p.store.command(dict(saved, id="stale"), transition)
    p = Project(tmp_path, delay=0)
    state = p.store.snapshot()
    assert state["team"] == team and state["team_history"][0]["team"] == first["team"]
    assert p.budget.summary()["requests"] == 0
    send(p, "launch", team=team)
    with pytest.raises(ValueError):
        p.store.command(dict(saved, id="late"), transition)
    p.advance()
    p = Project(tmp_path, delay=0)
    p.advance()
    review = p.enrich(p.store.snapshot())
    assert review["team_version"] == 2 and review["decision"]["kind"] == "review"
    assert len(review["candidates"]) == 4 and len(review["cards"]) == 3
    assert {c["member_id"] for c in review["candidates"]} == {m["id"] for m in members(team, "author")}
    assert any(c["minority"] for c in review["conflicts"])
    assert review["suggested"] is None and len(review["ballots"]) == 3
    assert review["budget"]["requests"] == 9
    assert all(r["version"] == 2 for r in review["budget"]["receipts"])
    author_bill = next(r for r in review["budget"]["members"] if r["member_id"] == author["id"])
    assert author_bill["spent"] == 40_000
    v1 = p.study.directory / "review/v1"
    assert _load(v1 / "team.json")["team"] == team
    send(p, "reconfigure")
    team["members"].append(dict(members(team, "judge")[0], name="Fourth", id="judge-four"))
    send(p, "launch", team=team)
    p.advance()
    p.advance()
    current = p.store.snapshot()
    assert len(current["ballots"]) == 4 and current["team_version"] == 3
    assert current["history"][-2]["ballots"] == review["ballots"]
    assert _load(v1 / "panel.json")["ballots"] == review["ballots"]
    assert p.budget.summary()["requests"] == 19
    send(p, "select", choice="RQ3")
    p.advance()
    assert p.store.snapshot()["decision"]["kind"] == "execution"
    assert (p.study.directory / "agenda/judge-4-response.json").is_file()
    assert p.study.status()["agenda_calls"] == 15
    assert not list(p.study.directory.glob("experiments/*/run"))


@pytest.mark.parametrize("change", [
    {"profile": "unknown"}, {"role": "author"}, {"id": "../x"}, {"limit": True},
    {"limit": 0}, {"strategy": "  "}, {"api_key": "untrusted"}, {"avatar": -1}, {"lens": "invented"},
])
def test_edits_are_bounded_and_never_change_the_original_gate(tmp_path, change):
    p = Project(tmp_path, team=True, demo=True, delay=0)
    before = p.store.snapshot()
    team = deepcopy(before["team"])
    team["members"][0].update(change)
    with pytest.raises(ValueError):
        send(p, "launch", team=team)
    assert p.store.snapshot() == before
    assert p.budget.summary()["requests"] == 0


def test_member_limit_denial_preserves_previous_charges_and_starts_no_call(tmp_path):
    p = Project(tmp_path, team=True, demo=True, delay=0)
    team = p.store.snapshot()["team"]
    members(team, "reader")[1]["limit"] = 1
    send(p, "launch", team=team)
    p.advance()
    state = p.store.snapshot()
    assert state["decision"]["kind"] == "team" and state["revision"] == 2
    assert p.budget.summary()["requests"] == 1
    assert p.budget.members()[0]["member_id"] == "reader-a"
    members(team, "reader")[1]["limit"] = 1_000_000
    send(p, "launch", team=team)
    p.advance()
    assert p.budget.summary()["requests"] == 3
    assert p.budget.members()[0]["requests"] == 2


def test_model_packets_carry_only_one_strategy_and_omit_other_work(tmp_path, monkeypatch):
    sent = []

    def respond(self, system, packet):
        role, data = packet["role"], packet["payload"]
        sent.append((self.model, role, data))
        self.usage.update(requests=1, reported_requests=1, prompt_tokens=20, completion_tokens=30)
        if role == "literature":
            return TasteDriver("event").respond(role, data)
        if role == "agenda":
            number = sum(task == "agenda" for _, task, _ in sent)
            return dict(cards=[proposals()["cards"][(number - 1) % 3]])
        assert role == "judge"
        return dict(ranking=list(data["cards"]), fund=["A"], objection="Selection bias", test="Negative control",
                    scores={k: dict(novelty=4, rigor=3, feasibility=5) for k in data["cards"]})

    monkeypatch.setattr(ChatDriver, "complete_json", respond)
    profiles = {key: dict(provider="compatible", base_url="http://127.0.0.1:11434/v1", model=key,
                          max_output_tokens=1024, input_per_million=1, output_per_million=2)
                for key in ("one", "two", "three")}
    models = dict(profiles=profiles, default="one", judges=list(profiles))
    p = Project(tmp_path, brief=taste_inputs()[0], models=models, cap=2_000_000, team=True)
    team = p.store.snapshot()["team"]
    for i, member in enumerate(team["members"]):
        member.update(strategy=f"Unique study aim {i}.", profile=list(profiles)[i % 3])
    send(p, "launch", team=team)
    p.advance()
    p.advance()
    assert len(sent) == 9
    for member, (model, task, body) in zip(team["members"][:9], sent, strict=True):
        assert model == member["profile"]
        assert body["research_strategy"]["guidance"] == member["strategy"]
        assert all(other["strategy"] not in str(body) for other in team["members"] if other != member)
        if task == "agenda":
            assert "cards" not in body and "ballots" not in body
        elif task == "judge":
            assert "prior_reading" not in body and "ballots" not in body
            assert all("id" not in c and "source_ids" not in c for c in body["cards"].values())
    state = p.store.snapshot()
    assert "base_url" not in str(state["profiles"])
    send(p, "revise", choice="RQ2", reason="What if we freeze the ordering in advance?")
    p = Project(tmp_path, models=models)
    p.advance()
    assert [r[1] for r in sent[9:]] == ["judge"] * 3
    assert p.store.snapshot()["cards"][1]["question"].startswith("What if")
    assert p.study.audit()["ok"]


def test_selected_question_survives_pool_reordering_and_real_execution(tmp_path):
    p = Project(tmp_path, demo=True, delay=0, team=True)
    team = p.store.snapshot()["team"]
    members(team, "author")[0]["lens"] = "rigor"
    send(p, "launch", team=team)
    p.advance()
    p.advance()
    review = p.store.snapshot()
    assert review["cards"][0]["id"] == "RQ1" and "信息量" in review["cards"][0]["question"]
    send(p, "supplement", reason="Check alternative explanations")
    p.advance()
    assert p.store.snapshot()["ballots"] == review["ballots"]
    send(p, "select", choice="RQ1")
    p.advance()
    send(p, "execute")
    p = Project(tmp_path, delay=0)
    p.advance()
    outcome = p.enrich(p.store.snapshot())
    assert outcome["status"] == "complete"
    assert "informative" in p.reports()["manuscript.md"].read_text(encoding="utf8")
    assert "Mean ratings" in p.reports()["study-report.html"].read_text(encoding="utf8")
    assert sum(r["spent"] for r in outcome["budget"]["members"]) == outcome["budget"]["spent"]
    assert len(outcome["budget"]["members"]) == len(team["members"])
    assert p.study.audit()["ok"]
    Project(tmp_path, delay=0).advance()
    assert outcome["seq"] == p.store.snapshot()["seq"]
