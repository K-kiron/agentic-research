"""The scripted study demonstrates traceability, not research quality."""

import json
from pathlib import Path

import pytest

from agentic_research.drivers import ScriptedDemoDriver
from agentic_research.research_contracts import validate_brief, validate_stage
from agentic_research.research_demo import ScriptedStudyDriver, run_study_demo


FIXTURES = Path(__file__).resolve().parents[1] / "src" / "agentic_research" / "fixtures"


def final_registry(baseline=2.5, selected=0.15, status="complete", correct=True):
    observations = []
    for candidate, error in (("baseline", baseline), ("selected", selected)):
        for seed in (101, 202):
            observations.append({
                "id": f"location_comparison:{candidate}:{seed}",
                "path": f"experiments/location_comparison/run/{candidate}/{seed}/result.json",
                "sha256": "a" * 64, "kind": "final", "candidate": candidate,
                "seed": seed, "correct": correct, "score": -error,
                "metrics": {"mean_absolute_error": error, "trials": 30},
            })
    return {"experiments": [{
        "id": "location_comparison", "hypothesis_ids": ["H1"], "status": status,
        "final_correct": correct, "observations": observations,
        "state": {"path": "experiments/location_comparison/run/state.json", "sha256": "b" * 64},
    }]}


def test_study_fixture_quotes_are_exact_and_synthetic():
    driver = ScriptedStudyDriver()
    brief = json.loads((FIXTURES / "study-brief.json").read_text(encoding="utf-8"))
    sources = {item["id"]: (FIXTURES / item["path"]).read_text(encoding="utf-8")
               for item in brief["sources"]}
    for item in brief["sources"]:
        assert item["url"].startswith("https://example.org/")
        assert "synthetic" in item["title"].lower()
    for work in driver.respond("literature", {})["works"]:
        assert work["quote"] in sources[work["source_id"]]
    limits = driver.respond("literature", {})["coverage_limits"]
    assert any("real literature search" in text.lower() for text in limits)


def test_scripted_planning_outputs_meet_shared_stage_contracts():
    brief = validate_brief(json.loads((FIXTURES / "study-brief.json").read_text(encoding="utf-8")))
    sources = {
        item["id"]: {**{key: value for key, value in item.items() if key != "path"},
                     "text": (FIXTURES / item["path"]).read_text(encoding="utf-8")}
        for item in brief["sources"]
    }
    documents = {}
    driver = ScriptedStudyDriver()
    for role in ("questions", "literature", "gap", "proposal", "design"):
        response = driver.respond(role, {"documents": documents, "sources": sources})
        documents[role] = validate_stage(role, response, documents, sources)


def test_study_driver_delegates_existing_campaign_roles():
    payload = {"cycle": 2, "task": {"rubrics": {"finite": "Finite"}}, "research_context": {}}
    for role in ("ideate", "implement"):
        assert ScriptedStudyDriver().respond(role, payload) == ScriptedDemoDriver().respond(role, payload)
    review_payload = {**payload, "evaluation": {"correct": True}}
    assert ScriptedStudyDriver().respond("review", review_payload) == ScriptedDemoDriver().respond(
        "review", review_payload,
    )


def test_design_question_matches_selected_rq_and_keeps_sources_standalone():
    driver = ScriptedStudyDriver()
    questions = driver.respond("questions", {})
    question = next(item["question"] for item in questions["candidates"]
                    if item["id"] in questions["selected_rq_ids"])
    design = driver.respond("design", {})
    experiment, = design["experiments"]
    assert experiment["task"]["question"] == question
    for key, text in experiment["sources"].items():
        assert experiment["task"][key] == key + ".py"
        compile(text, key + ".py", "exec")
    assert "not performed" in experiment["ablation"].lower()


@pytest.mark.parametrize(("baseline", "selected", "verdict"), [
    (2.5, 0.15, "supported"), (0.1, 0.2, "not_supported"), (0.6, 0.2, "not_supported"),
])
def test_synthesis_follows_actual_final_metrics_and_cites_every_observation(baseline, selected, verdict):
    evidence = final_registry(baseline, selected)
    result = ScriptedStudyDriver().respond("synthesis", {"evidence": evidence})
    answer, = result["answers"]
    assert answer["verdict"] == verdict
    expected = [item["id"] for item in evidence["experiments"][0]["observations"]]
    assert answer["evidence_ids"] == expected
    assert result["contributions"][0]["evidence_ids"] == expected
    assert "mechanism" in " ".join(answer["limitations"]).lower()
    assert "novelty" in result["contributions"][0]["statement"].lower()


@pytest.mark.parametrize("change", ["failed", "incorrect", "missing", "no_metrics"])
def test_synthesis_is_inconclusive_for_unusable_final_evidence(change):
    evidence = final_registry()
    experiment = evidence["experiments"][0]
    if change == "failed":
        experiment["status"] = "final_failed"
    elif change == "incorrect":
        experiment["final_correct"] = False
        experiment["observations"][0]["correct"] = False
    elif change == "missing":
        experiment["observations"] = []
    else:
        experiment["observations"][0]["metrics"] = {}
    result = ScriptedStudyDriver().respond("synthesis", {"evidence": evidence})
    assert result["answers"][0]["verdict"] == "inconclusive"
    assert result["contributions"][0]["status"] == "unresolved"


def test_scripted_study_runs_real_local_trials_and_writes_reviewable_report(tmp_path):
    directory = tmp_path / "study"
    state, report = run_study_demo(directory)
    assert state["status"] == "complete", state.get("error")
    assert state["used"] == {"agent_calls": 6}
    assert state["driver"] == ScriptedStudyDriver.name
    assert set(state["documents"]) == {"questions", "literature", "gap", "proposal", "design", "synthesis"}
    assert report == directory / "study-report.html"
    assert report.is_file()
    conclusion = json.loads((directory / "conclusion.json").read_text(encoding="utf-8"))
    assert conclusion["answers"][0]["verdict"] == "supported"
    evidence = json.loads((directory / "evidence.json").read_text(encoding="utf-8"))
    experiment, = evidence["experiments"]
    assert experiment["status"] == "complete"
    assert len(experiment["observations"]) == 4
    assert all((directory / item["path"]).is_file() for item in experiment["observations"])
    child = json.loads((directory / "experiments/location_comparison/run/state.json").read_text(encoding="utf-8"))
    assert child["used"]["final_evaluations"] == 4
    assert child["cycles"][0]["search"]["correct"] is False
    assert child["final"]["selected"]["score"] > child["final"]["baseline"]["score"]
    with pytest.raises(FileExistsError):
        run_study_demo(directory)
