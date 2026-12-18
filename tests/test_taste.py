"""Replay actual records without calling a model or fetching the upstream data."""
from copy import deepcopy
import csv
import json
from statistics import mean

import pytest

from agentic_research.core import Campaign
from agentic_research.fixtures.taste_evaluator import evaluate
from agentic_research.study import Study
from agentic_research.taste import OBJECTIVES, run_taste_study, taste_inputs


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    directory = tmp_path_factory.mktemp("replay") / "study"
    state, report = run_taste_study(directory)
    assert state["status"] == "complete", state.get("error")
    return directory, state, report


def test_replay_uses_all_records_and_exact_tie_expectations():
    brief, _ = taste_inputs()
    data = (brief.parent / "taste-data.txt").read_text(encoding="utf-8")
    rows = list(csv.DictReader(data.splitlines()))
    assert len(rows) == 415
    assert sum(int(row["good"]) for row in rows) == 194
    assert sum(int(row["good_bno"]) for row in rows) == 73
    paper = 260929233  # one condition did not submit its five experiments
    policy = {"POLICY_ID": 0, "priority": lambda *args: 0}
    scores = evaluate(policy, data, paper, "good_bno")
    assert scores["metrics"]["groups"] == scores["metrics"]["ties"] == 11
    assert scores["score"] == pytest.approx(5 / 55)
    assert scores["metrics"]["auditors_first"] == pytest.approx(0.2)
    with pytest.raises(ValueError, match="Unknown paper"):
        evaluate(policy, data, 123, "good_bno")


def test_replay_selects_by_development_performance_and_reports_negative_result(replay):
    directory, state, report = replay
    assert Study(directory).audit()["ok"]
    child = Campaign(directory / "experiments/selection/run")
    result = child.status()
    assert result["used"] == {"agent_calls": 12, "search_evaluations": 20, "final_evaluations": 6}
    assert result["sealed"] and result["best"]["cycle"] == 4
    assert result["best"]["score"] == pytest.approx(1 / 3)
    assert result["final"]["baseline"]["score"] == pytest.approx(0.11363636)
    assert result["final"]["selected"]["score"] == pytest.approx(0.08585859)
    assert child.audit()["ok"]
    with pytest.raises(ValueError, match="sealed"):
        child.run(taste_inputs()[1])
    question, = state["documents"]["synthesis"]["answers"]
    assert question["verdict"] == "not_supported"
    assert len(question["evidence_ids"]) == 6
    assert "8.59% versus 11.36%" in report.read_text(encoding="utf-8")
    assert "despite missing" in question["answer"]
    with pytest.raises(FileExistsError):
        run_taste_study(directory)


def test_no_final_papers_in_search_agent_payloads(replay):
    directory, state, _ = replay
    experiment, = state["documents"]["design"]["experiments"]
    search = experiment["sources"]["search_evaluator"]
    final = experiment["sources"]["final_evaluator"]
    assert "2608.02602" in search and "2608.02602" not in final
    assert "2609.29233" in final
    requests = list((directory / "experiments/selection/run/cycles").glob("*/*-request.json"))
    assert len(requests) == 12
    for request in requests:
        content = request.read_text(encoding="utf-8")
        for seed in experiment["task"]["final_seeds"]:
            assert str(seed) not in content
            assert f"{seed // 100000}.{seed % 100000:05}" not in content
        assert "final_evaluator" not in json.loads(content)["task"]


@pytest.mark.parametrize("cause", ["missing", "failed", "mismatched", "inconsistent_selector"])
def test_replay_refuses_incomplete_or_inconsistent_evidence(replay, cause):
    _, state, _ = replay
    evidence = deepcopy(state["execution"])
    exp, = evidence["experiments"]
    if cause == "missing":
        exp["observations"].pop()
    elif cause == "failed":
        exp["final_correct"] = False
    elif cause == "mismatched":
        exp["observations"][0]["metrics"]["good_bno"] = 1.0
    else:
        exp["observations"][-1]["metrics"]["policy_id"] = 1
    result = taste_inputs()[1].respond("synthesis", {"evidence": evidence})
    assert result["answers"][0]["verdict"] == "inconclusive"
    assert result["contributions"][0]["status"] == "unresolved"


def test_objective_changes_the_scientific_question_and_result(tmp_path):
    directory = tmp_path / "event"
    state, _ = run_taste_study(directory, objective="event")
    assert state["status"] == "complete", state.get("error")
    observations = state["execution"]["experiments"][0]["observations"]
    assert all(o["score"] == o["metrics"]["event"] for o in observations)
    assert mean(o["score"] for o in observations if o["candidate"] == "selected") == pytest.approx(0.68434343)
    assert state["documents"]["synthesis"]["answers"][0]["verdict"] == "supported"
    evidence = directory / observations[0]["path"]
    evidence.write_text("{}", encoding="utf-8")
    assert not Study(directory).audit()["ok"]


def test_invalid_objective_rejected_before_writes(tmp_path):
    with pytest.raises(ValueError, match="objective"):
        run_taste_study(tmp_path / "invalid", objective="unregistered")
    assert not (tmp_path / "invalid").exists()
    for objective in OBJECTIVES:
        _, driver = taste_inputs(objective)
        assert objective in driver.question
