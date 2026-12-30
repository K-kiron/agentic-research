"""One offline project from a bare topic to a reopened, PI-approved manuscript."""

from inspect import getsource
from io import BytesIO
import json
from random import Random
from zipfile import ZipFile

import pytest
import test_discovery as discovery_fixture
from test_analysis_review import archive
from test_claim_workflow import audit
from test_discovery import FIRST, REF, ROUTES, network  # noqa: F401
from test_isolated_lab import command
from test_paper_workflow import answer, command as paper_command, done

from agentic_research import discovery, isolated_runner
from agentic_research.paper_workflow import PaperDesk, PaperError
from agentic_research.workspace import Project

QUESTION = "Does faster service reduce average waiting time in simulated batches?"
QUOTE = "The baseline processes jobs in arrival order."
ARTICLE = "A study of service rates.\n" + QUOTE


def measure(seed):
    jobs = Random(seed).randint(3, 30)
    # All jobs arrive together. Each waits for its predecessors to finish.
    return dict(baseline=(jobs - 1) / 2, candidate=(jobs - 1) / 4)


PROGRAM = ("import json, sys\nfrom random import Random\n" + getsource(measure)
           + "rows = [dict(seed=s, **measure(s)) for s in json.load(sys.stdin)['seeds']]\n"
           + "print(json.dumps(dict(observations=rows)))")


def experiment(role, data):
    if role == "design":
        assert data["references"]["p1"]["notes"][0]["quote"] == QUOTE
        return dict(applicable=True, hypothesis=QUESTION, method="Halve service time.",
                    controls="Same batch of jobs.", limits="Simulation only.", metric="mean wait",
                    unit="seconds", direction="lower", threshold=0, samples=8, parameters={},
                    analysis=dict(test="sign", alpha=0.05, unit="batch", rationale="Probability of a win",
                                  sensitivity=dict(test="sign", alpha=0.01), rule="require_agreement"))
    if role == "implement":
        return dict(source=PROGRAM)
    if role == "review":
        return dict(analysis="The pilot used paired batches.", next_step="validate")
    assert role == "synthesis" and data["measurements"]["verdict"] == "supported"
    return dict(finding="Waiting times fell.", limitations="Simulation only.", next_step="Test staggered arrivals.")


def test_topic_to_approved_manuscript(tmp_path, monkeypatch, network):  # noqa: F811
    runs = []

    def run(code, inputs, runtime):
        assert code == PROGRAM and len(runs) < 2
        runs.append(inputs["seeds"])
        # Run only our trusted measurement function, never the submitted source on the host.
        rows = [dict(seed=s, **measure(s)) for s in inputs["seeds"]]
        return dict(ok=True, stdout=json.dumps(dict(observations=rows)), stderr="",
                    exit_code=0, error=None, elapsed_ms=1)

    corpus, respond = discovery_fixture.corpus, discovery_fixture.respond

    def dispatch(request):
        role, data = request["role"], request["payload"]
        if "experiment_task" in data:
            return experiment(role, data)
        if data.get("claim_task") == "audit":
            return audit(data)
        if "paper_version" in data:
            reply = answer(data)
            if "focus" in data:
                assert data["claim_evidence"] and "reviews" not in data
                if data["paper_version"] == 2:
                    return dict(reply, recommendation="accept", request="Keep the unit.")
                return reply
            draft = reply.get("draft", reply)
            draft["quotes"]["S1"] = QUOTE
            for section, (row,) in draft["sections"].items():
                if section == "related_work":
                    row.update(text=QUOTE, refs=["S1"])
                else:
                    row["refs"] = ["P" if section in ("introduction", "methods", "limitations") else "R"]
            return reply
        reply = respond(request)
        if data.get("discovery_task") == "read" and data["id"] == FIRST:
            reply["notes"][0]["span"] = "s2"
        if data.get("discovery_task") == "assess":
            reply["question"] = QUESTION
        if role == "agenda" and "question" in data["discovery"]:
            reply["cards"][0]["question"] = data["discovery"]["question"]
        return reply

    monkeypatch.setattr(discovery_fixture, "corpus", lambda item: dict(corpus(item), text=ARTICLE)
                        if item["id"] == FIRST else corpus(item))
    monkeypatch.setattr(discovery_fixture, "respond", dispatch)
    monkeypatch.setattr(isolated_runner, "inspect_runtime", lambda: dict(image_id="fixture"))
    monkeypatch.setattr(isolated_runner, "run_program", run)
    brief = discovery.topic_brief(tmp_path / "inputs", "Queue scheduling", 12)
    project = Project(tmp_path / "live", brief=brief, discovery=True, team=True, models=ROUTES, cap=2_000_000)
    initial = project.store.snapshot()
    assert not initial["sources"] and not any(network.values())
    command(project, "launch", team=initial["team"], team_version=1)
    for _ in range(3):
        project.advance()
    review = project.store.snapshot()
    assert not PaperDesk.available(review)
    assert network["read"] == [FIRST, REF] and len(review["ballots"]) == 3
    assert len(review["cards"]) == 4 and review["cards"][0]["question"] == QUESTION
    command(project, "select", choice="RQ1", experiment="isolated")
    archive(project)
    sealed = project.store.snapshot()
    assert PaperDesk.available(sealed) and set(runs[0]).isdisjoint(runs[1])
    desk = PaperDesk(project)
    desk.command(paper_command(desk.snapshot(), claim_budget=24))
    view = done(desk)
    assert view["phase"] == "decision", view["events"][-3:]
    first, revised = view["drafts"]
    assert len(first["reviews"]) == len(revised["responses"]) == len(revised["reviews"]) == 3
    for draft in (first, revised):
        related, = [row for row in draft["claim_rows"] if row["section"] == "related_work"]
        link, = related["claims"][0]["links"]
        assert link["id"] == "S1.1" and link["paper_id"] == FIRST
        assert link["quote"] == QUOTE and link["offset"] == ARTICLE.index(QUOTE)
    with pytest.raises(PaperError):
        desk.file("manuscript.zip")
    desk.command(paper_command(view, "approve"))
    desk.close()
    reopened = Project(project.root, models=ROUTES)
    with ZipFile(BytesIO(PaperDesk(reopened).file("manuscript.zip"))) as bundle:
        history = json.loads(bundle.read("history.json"))
        assert history["session"]["phase"] == "approved"
        assert history["evidence"]["question"] == QUESTION
        assert history["evidence"]["receipt"]["summary"] == sealed["lab"]["result"]
        assert history["evidence"]["pairs"] == [measure(s) for s in runs[1]]
        paper = bundle.read("paper.md").decode()
        assert QUOTE in paper and "Paired queue delays." in paper
    assert reopened.store.snapshot() == sealed and reopened.study.audit()["ok"]
    assert len(runs) == 2 and reopened.budget.summary()["requests"] == len(network["calls"])
