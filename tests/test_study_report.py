import json
from html.parser import HTMLParser
from urllib.parse import unquote

import pytest

from agentic_research.study_report import render_study_report


class ReadOnlyStudy:
    def __init__(self, directory, state, audit=None):
        self.directory = directory
        self.state = state
        self.audit_result = audit or {"ok": True, "errors": []}

    def status(self):
        return self.state

    def audit(self):
        return self.audit_result


def study_fixture(tmp_path):
    source = tmp_path / "sources" / "s1.txt"
    source.parent.mkdir()
    source.write_text("A small local source.", encoding="utf-8")
    (tmp_path / "brief.json").write_text(json.dumps({
        "as_of": "2026-01-02", "sources": [{"id": "s1", "title": "Source <one>",
        "url": "https://example.org/source?a=1&b=2", "published": None,
        "accessed": "2026-01-01", "path": "sources/s1.txt"}],
    }), encoding="utf-8")
    observation = tmp_path / "experiments/e1/run/evaluations/final.json"
    observation.parent.mkdir(parents=True)
    observation.write_text("{}", encoding="utf-8")
    report = observation.parent.parent / "report.html"
    report.write_text("child report", encoding="utf-8")
    state = {
        "name": "A study", "topic": "A topic", "status": "complete", "driver": "fixture",
        "used": {"agent_calls": 6}, "budget": {"agent_calls": 6},
        "documents": {
            "questions": {"candidates": [{"id": "rq1", "question": "Does it work?",
                "importance": "Worth measuring", "feasibility": "A local test",
                "decision": "pursue", "reason": "A tractable question"}], "selected_rq_ids": ["rq1"]},
            "literature": {"works": [{"source_id": "s1", "role": "other", "method": "A note",
                "findings": "A limited result", "limitations": "One fixture", "quote": "small local"}],
                "coverage": "sufficient", "coverage_limits": ["One supplied source"],
                "search_queries": ["local query"]},
            "gap": {"decision": "proceed", "rationale": "A bounded gap", "gaps": [{"id": "g1",
                "rq_id": "rq1", "statement": "An unresolved comparison", "source_ids": ["s1"],
                "insufficiency": "No comparison", "counterevidence": "Small scope"}]},
            "proposal": {"hypotheses": [{"id": "h1", "rq_id": "rq1", "gap_id": "g1",
                "statement": "It may work", "mechanism": "A robust estimate", "assumptions": ["Fixed data"],
                "alternatives": ["No effect"], "falsification": "It fails the comparison",
                "contribution": "Expected local evidence"}]},
            "design": {"experiments": [{"id": "e1", "hypothesis_ids": ["h1"], "purpose": "comparison",
                "comparison": "Baseline versus candidate", "metric": "Error", "analysis_plan": "Seed means",
                "success_rule": "Lower error", "failure_rule": "No reduction", "controls": ["Fixed seeds"],
                "ablation": "Not applicable to this fixture", "uncertainty": "Limited seeds",
                "confounders": ["Synthetic data"]}], "limitations": ["No external validity test"]},
            "synthesis": {"answers": [{"rq_id": "rq1", "verdict": "supported", "answer": "Within this fixture",
                "hypothesis_ids": ["h1"], "experiment_ids": ["e1"], "evidence_ids": ["e1:baseline:1"],
                "limitations": ["Small test"], "alternative_explanations": ["Fixture selection"]}],
                "contributions": [{"hypothesis_id": "h1", "status": "supported", "statement": "Local evidence",
                    "evidence_ids": ["e1:baseline:1"]}], "next_questions": ["Does it generalize?"]},
        },
        "execution": {"experiments": [{"id": "e1", "hypothesis_ids": ["h1"], "status": "complete",
            "final_correct": True, "state": {"path": "experiments/e1/run/state.json", "sha256": "abc"},
            "observations": [{"id": "e1:baseline:1", "path": observation.relative_to(tmp_path).as_posix(),
                "sha256": "abc", "candidate": "baseline", "seed": 1, "correct": True,
                "score": 0.5, "metrics": {"error": 0.5}}]}]},
    }
    return ReadOnlyStudy(tmp_path, state)


def test_complete_report_has_readable_stages_and_evidence(tmp_path):
    study = study_fixture(tmp_path)
    path = render_study_report(study)
    assert path == tmp_path / "study-report.html"
    result = path.read_text(encoding="utf-8")
    for phrase in ["Research questions", "Why these questions matter", "Literature review", "Research gap",
                   "Expected contributions", "Hypotheses and mechanisms", "Experiment design",
                   "Answers and contribution assessment", "Within this fixture", "Expected local evidence",
                   "One supplied source", "2026-01-02", "not live retrieval", "not scientific validation"]:
        assert phrase in result
    assert 'href="experiments/e1/run/report.html"' in result
    assert 'href="experiments/e1/run/evaluations/final.json"' in result
    assert 'href="sources/s1.txt"' in result
    assert "e1:baseline:1" in result
    assert '<pre>' not in result

    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids = set()
            self.fragments = set()

        def handle_starttag(self, tag, attributes):
            attrs = dict(attributes)
            if "id" in attrs:
                self.ids.add(attrs["id"])
            if attrs.get("href", "").startswith("#"):
                self.fragments.add(unquote(attrs["href"][1:]))

    links = Links()
    links.feed(result)
    assert links.fragments <= links.ids


def test_rejected_and_incomplete_stages_are_explicit(tmp_path):
    study = study_fixture(tmp_path)
    study.state["status"] = "rejected"
    study.state["documents"] = {"questions": {"candidates": [], "selected_rq_ids": []}}
    study.state["execution"] = None
    result = render_study_report(study).read_text(encoding="utf-8")
    assert "rejected" in result
    assert "No research question was selected" in result
    assert "Not completed or accepted" in result
    assert "No experiment execution evidence" in result
    assert 'href="conclusion.json"' not in result


def test_escapes_prose_and_rejects_unsafe_links(tmp_path):
    study = study_fixture(tmp_path)
    study.state["name"] = '<script>alert("x")</script>'
    study.state["error"] = '<img src=x onerror="bad()">'
    brief = json.loads((tmp_path / "brief.json").read_text(encoding="utf-8"))
    brief["sources"][0]["url"] = "javascript:alert(1)"
    brief["sources"][0]["path"] = "../outside.txt"
    (tmp_path / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
    observations = study.state["execution"]["experiments"][0]["observations"]
    observations[0]["path"] = "https://evil.example/result.json"
    result = render_study_report(study).read_text(encoding="utf-8")
    assert '<script>' not in result
    assert '&lt;script&gt;' in result
    assert '<img src=x' not in result
    assert 'href="javascript:' not in result
    assert 'href="../outside' not in result
    assert 'href="https://evil' not in result
    assert "unavailable or unsafe" in result


def test_missing_files_and_failed_execution_remain_visible(tmp_path):
    study = study_fixture(tmp_path)
    experiment = study.state["execution"]["experiments"][0]
    experiment["status"] = "blocked"
    experiment["final_correct"] = False
    experiment["observations"][0]["path"] = "experiments/e1/run/missing.json"
    (tmp_path / "experiments/e1/run/report.html").unlink()
    result = render_study_report(study).read_text(encoding="utf-8")
    assert "blocked" in result
    assert "Final correctness:</b> False" in result
    assert 'href="experiments/e1/run/missing.json"' not in result
    assert 'href="experiments/e1/run/report.html"' not in result


def test_failed_unaccepted_stage_links_retained_attempt(tmp_path):
    study = study_fixture(tmp_path)
    study.state["documents"] = {"questions": study.state["documents"]["questions"]}
    study.state["status"] = "blocked"
    study.state["execution"] = None
    phase = tmp_path / "phases/literature"
    phase.mkdir(parents=True)
    (phase / "error.txt").write_text("Invalid quote", encoding="utf-8")
    (phase / "response.json").write_text("{}", encoding="utf-8")
    result = render_study_report(study).read_text(encoding="utf-8")
    assert "Failed stage attempt retained" in result
    assert 'href="phases/literature/error.txt"' in result
    assert 'href="phases/literature/response.json"' in result


def test_changed_evidence_blocks_report_without_overwriting(tmp_path):
    study = study_fixture(tmp_path)
    study.audit_result = {"ok": False, "errors": ["changed source"]}
    destination = tmp_path / "study-report.html"
    destination.write_text("previous report", encoding="utf-8")
    with pytest.raises(ValueError, match="changed source"):
        render_study_report(study)
    assert destination.read_text(encoding="utf-8") == "previous report"
