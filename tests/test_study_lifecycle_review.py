"""Regression checks for source identity, durable state, and STOP boundaries."""

import json
from pathlib import Path

from agentic_research.core import Campaign, _json
from agentic_research.research_demo import ScriptedStudyDriver
from agentic_research.study import Study


FIXTURES = Path(__file__).resolve().parents[1] / "src" / "agentic_research" / "fixtures"
JSON_LIMIT = 2_097_152


def fixture_study(tmp_path):
    return Study.create(FIXTURES / "study-brief.json", tmp_path / "study")


def test_source_snapshot_preserves_utf8_crlf_bytes(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    original = "Synthetic provenance: naïve estimate.\r\nSecond line.\r\n".encode("utf-8")
    (inputs / "source.txt").write_bytes(original)
    brief = {
        "version": 1, "name": "CRLF provenance", "topic": "Preserve supplied source bytes",
        "as_of": "2026-01-01", "budget": {"agent_calls": 0},
        "sources": [{"id": "note", "title": "Synthetic note", "url": "https://example.org/note",
                     "published": None, "accessed": "2026-01-01", "path": "source.txt"}],
    }
    brief_path = inputs / "brief.json"
    brief_path.write_text(json.dumps(brief), encoding="utf-8")
    study = Study.create(brief_path, tmp_path / "study")
    assert (study.directory / "sources/note.txt").read_bytes() == original
    assert study.audit() == {"ok": True, "errors": []}


def test_individually_bounded_stage_documents_can_accumulate_beyond_json_limit(tmp_path):
    study = fixture_study(tmp_path)

    class LargeStages(ScriptedStudyDriver):
        def __init__(self):
            self.calls = []
            self.responses = {}

        def respond(self, role, payload):
            self.calls.append(role)
            result = super().respond(role, payload)
            if role == "questions":
                result["candidates"][0]["importance"] = "x" * 700_000
                result["candidates"][0]["feasibility"] = "y" * 500_000
            elif role == "literature":
                result["works"][0]["method"] = "x" * 600_000
                result["works"][0]["findings"] = "y" * 600_000
            self.responses[role] = result
            return result

    driver = LargeStages()
    first = study.plan(driver, stages=1)
    assert first["status"] == "paused", first.get("error")
    second = study.plan(driver, stages=1)
    assert second["status"] == "paused", second.get("error")
    assert all(len(_json(driver.responses[role]).encode("utf-8")) < JSON_LIMIT
               for role in ("questions", "literature"))
    assert len(_json(second["documents"]).encode("utf-8")) > JSON_LIMIT
    assert study.state_path.stat().st_size < JSON_LIMIT
    reopened = Study(study.directory)
    assert reopened.status()["documents"] == second["documents"]
    third = reopened.plan(driver, stages=1)
    assert third["status"] == "paused", third.get("error")
    assert set(third["documents"]) == {"questions", "literature", "gap"}
    assert driver.calls == ["questions", "literature", "gap"]
    assert third["used"]["agent_calls"] == 3
    assert reopened.audit() == {"ok": True, "errors": []}


def test_stop_during_valid_research_call_accepts_result_and_resumes_next_stage(tmp_path):
    study = fixture_study(tmp_path)
    sentinel = study.directory / "STOP"

    class StopAfterResponse(ScriptedStudyDriver):
        def __init__(self):
            self.calls = []

        def respond(self, role, payload):
            self.calls.append(role)
            result = super().respond(role, payload)
            if role == "questions":
                sentinel.touch()
            return result

    driver = StopAfterResponse()
    stopped = study.plan(driver)
    assert stopped["status"] == "stopped", stopped.get("error")
    assert set(stopped["documents"]) == {"questions"}
    assert stopped["pending"] is None
    assert stopped["used"]["agent_calls"] == 1
    assert driver.calls == ["questions"]
    accepted_bytes = (study.directory / "phases/questions/response.json").read_bytes()
    sentinel.unlink()
    resumed = Study(study.directory).plan(driver, stages=1)
    assert resumed["status"] == "paused", resumed.get("error")
    assert set(resumed["documents"]) == {"questions", "literature"}
    assert driver.calls == ["questions", "literature"]
    assert resumed["used"]["agent_calls"] == 2
    assert (study.directory / "phases/questions/response.json").read_bytes() == accepted_bytes
    assert study.audit() == {"ok": True, "errors": []}


def test_root_stop_after_final_baseline_prevents_selected_dispatch_and_stays_sealed(tmp_path, monkeypatch):
    study = fixture_study(tmp_path)
    driver = ScriptedStudyDriver()
    assert study.plan(driver)["status"] == "planned"
    original_evaluate = Campaign._evaluate

    def stop_after_final_baseline(campaign, candidate, phase, label, cycle=None):
        result = original_evaluate(campaign, candidate, phase, label, cycle)
        if phase == "final" and label == "baseline":
            (study.directory / "STOP").touch()
        return result

    monkeypatch.setattr(Campaign, "_evaluate", stop_after_final_baseline)
    study.execute(driver)
    run_dir = study.directory / "experiments/location_comparison/run"
    child = Campaign(run_dir).status()
    assert child["sealed"] is True
    assert child["final"]["baseline"]["correct"] is True
    assert child["final"]["selected"] is None
    assert child["used"]["final_evaluations"] == 2
    assert not (run_dir / "evaluations/final/selected").exists()
    (study.directory / "STOP").unlink()
    study.execute(driver)
    assert Campaign(run_dir).status()["used"]["final_evaluations"] == 2
    assert not (run_dir / "evaluations/final/selected").exists()
    assert study.audit() == {"ok": True, "errors": []}
