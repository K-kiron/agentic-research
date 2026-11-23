"""Behavior checks for the research workflow, not autonomous research quality."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


def write_brief(tmp_path, calls=6):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "source.txt").write_text("A synthetic note: the mean responds to outliers.", encoding="utf-8")
    brief = {
        "version": 1, "name": "test study", "topic": "Robust location estimation",
        "as_of": "2026-11-22", "budget": {"agent_calls": calls},
        "sources": [{"id": "note", "title": "Synthetic test note", "url": "https://example.org/note",
                     "published": None, "accessed": "2026-11-22", "path": "source.txt"}],
    }
    path = inputs / "brief.json"
    path.write_text(json.dumps(brief), encoding="utf-8")
    return path


def question(decision="pursue"):
    return {"candidates": [{"id": "rq1", "question": "Does the median reduce error?",
                             "importance": "Outliers can corrupt location estimates.",
                             "feasibility": "A bounded numerical experiment is available.",
                             "decision": decision, "reason": "Synthetic test protocol."}],
            "selected_rq_ids": ["rq1"] if decision == "pursue" else []}


class PlanningDriver:
    name = "test-study-driver"

    def __init__(self, reject=False):
        self.calls = []
        self.reject = reject

    def respond(self, role, payload):
        self.calls.append((role, payload))
        if role == "questions":
            return question("reject" if self.reject else "pursue")
        if role == "literature":
            return {"works": [], "coverage": "insufficient", "coverage_limits": ["Only a synthetic note."],
                    "search_queries": ["robust location estimation"]}
        raise AssertionError(f"Unexpected stage: {role}")


def test_cli_initializes_research_without_executing_a_driver(tmp_path):
    brief = write_brief(tmp_path)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    result = subprocess.run([sys.executable, "-m", "agentic_research", "study-init", "--brief", str(brief),
                             "--study-dir", str(tmp_path / "study")], capture_output=True, text=True,
                            env=environment, timeout=30)
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["kind"] == "study"
    assert state["used"] == {"agent_calls": 0}
    assert state["documents"] == {}


def make_study(tmp_path, calls=6):
    from agentic_research.study import Study
    return Study.create(write_brief(tmp_path, calls), tmp_path / "study")


def test_rejected_rq_cannot_execute_or_synthesize(tmp_path):
    study = make_study(tmp_path)
    driver = PlanningDriver(reject=True)
    assert study.plan(driver)["status"] == "rejected"
    assert len(driver.calls) == 1
    with pytest.raises(ValueError, match="planned"):
        study.execute(driver)
    with pytest.raises(ValueError, match="execution"):
        study.synthesize(driver)
    assert study.plan(driver)["used"]["agent_calls"] == 1


def test_insufficient_literature_requires_revision_without_inventing_a_gap(tmp_path):
    study = make_study(tmp_path)
    driver = PlanningDriver()
    state = study.plan(driver)
    assert state["status"] == "revision_required"
    assert list(state["documents"]) == ["questions", "literature"]
    assert state["used"]["agent_calls"] == 2
    assert study.audit()["ok"]


def test_budget_is_persisted_and_cannot_be_reset_by_resuming(tmp_path):
    study = make_study(tmp_path, calls=1)
    driver = PlanningDriver()
    assert study.plan(driver)["status"] == "limited"
    assert study.plan(driver)["status"] == "limited"
    assert len(driver.calls) == 1
    assert study.status()["used"]["agent_calls"] == 1


def test_interrupted_call_is_charged_and_not_replayed(tmp_path):
    study = make_study(tmp_path)

    class Crash(PlanningDriver):
        def respond(self, role, payload):
            assert study.status()["pending"]["phase"] == role
            assert study.status()["used"]["agent_calls"] == 1
            raise KeyboardInterrupt("simulate process death")

    with pytest.raises(KeyboardInterrupt):
        study.plan(Crash())
    resumed = type(study)(study.directory)
    driver = PlanningDriver()
    state = resumed.plan(driver)
    assert state["status"] == "interrupted"
    assert state["used"]["agent_calls"] == 1
    assert not driver.calls
    assert (study.directory / "phases/questions/request.json").exists()


def test_invalid_response_retained_and_not_retried(tmp_path):
    study = make_study(tmp_path)

    class Invalid(PlanningDriver):
        def respond(self, role, payload):
            return {"unsupported": "missing required research reasoning"}

    assert study.plan(Invalid())["status"] == "blocked"
    assert study.status()["used"]["agent_calls"] == 1
    assert (study.directory / "phases/questions/response.json").exists()
    assert (study.directory / "phases/questions/error.txt").exists()
    driver = PlanningDriver()
    study.plan(driver)
    assert not driver.calls


def test_source_snapshot_and_mutation_detection(tmp_path):
    study = make_study(tmp_path)
    (tmp_path / "inputs/source.txt").write_text("Original input changed", encoding="utf-8")
    assert study.audit()["ok"]
    (study.directory / "sources/note.txt").write_text("Snapshot changed", encoding="utf-8")
    assert not study.audit()["ok"]
    driver = PlanningDriver()
    assert study.plan(driver)["status"] == "blocked"
    assert not driver.calls


def test_stop_and_incremental_planning_preserve_driver_identity(tmp_path):
    study = make_study(tmp_path)
    sentinel = study.directory / "STOP"
    sentinel.touch()
    driver = PlanningDriver()
    assert study.plan(driver)["status"] == "stopped"
    assert not driver.calls
    sentinel.unlink()
    assert study.plan(driver, stages=1)["status"] == "paused"
    assert len(driver.calls) == 1
    other = PlanningDriver()
    other.name = "different-driver"
    assert study.plan(other)["status"] == "blocked"
    assert not other.calls


def test_synthesis_before_experiments_is_refused_without_spending_budget(tmp_path):
    study = make_study(tmp_path)
    with pytest.raises(ValueError, match="execution"):
        study.synthesize(PlanningDriver())
    assert study.status()["used"]["agent_calls"] == 0


def test_unreadable_accepted_response_blocks_resumed_study_without_replay(tmp_path):
    study = make_study(tmp_path)
    study.plan(PlanningDriver(), stages=1)
    (study.directory / "phases/questions/response.json").write_text("not JSON", encoding="utf-8")
    resumed = type(study)(study.directory)
    driver = PlanningDriver()
    state = resumed.plan(driver)
    assert state["status"] == "blocked"
    assert "Artifact changed" in state["error"]
    assert not driver.calls
    stored = json.loads((study.directory / "state.json").read_text(encoding="utf-8"))
    assert "questions" in stored["documents"]
    assert stored["used"]["agent_calls"] == 1
