import re

import pytest

from agentic_research.manuscript import manuscript_text
from agentic_research.research_demo import ScriptedStudyDriver, _FIXTURES, run_study_demo
from agentic_research.study import Study


def test_draft_links_scores_and_identifies_the_frozen_candidate(tmp_path):
    directory = tmp_path / "study"
    run_study_demo(directory)
    study = Study(directory)
    draft = manuscript_text(study)
    assert draft == manuscript_text(study)
    assert not (directory / "manuscript.md").exists()
    assert "Median under contamination (cycle 2)" in draft
    assert "Search cycles 1, 3 did not advance" in draft
    assert "Counterevidence" in draft and "Alternative explanations" in draft
    assert "synthetic" in draft and "mean absolute error" in draft
    for link in re.findall(r"\]\(([^)]+)\)", draft):
        assert link.startswith("https://example.org/") or (directory / link).is_file()
    record, = study.status()["execution"]["experiments"]
    for item in record["observations"]:
        assert item["id"] in draft and item["path"] in draft
    (directory / record["observations"][0]["path"]).write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="changed evidence"):
        manuscript_text(study)


@pytest.mark.parametrize("fail", [False, True])
def test_block_unfinished_studies_and_retain_negative_results(tmp_path, fail):
    class Driver(ScriptedStudyDriver):
        def respond(self, role, payload):
            result = super().respond(role, payload)
            if role == "implement":
                # The baseline and all candidates are equal.
                result["source"] = "def estimate(values): return sum(values) / len(values)"
            if role == "design" and fail:
                result["experiments"][0]["sources"]["final_evaluator"] = "raise SystemExit(1)"
            if role == "synthesis":
                result["next_questions"] = ["<img>\n# injected [click](javascript:bad)"]
            return result

    study = Study.create(_FIXTURES / "study-brief.json", tmp_path / "study")
    driver = Driver()
    study.plan(driver)
    with pytest.raises(ValueError, match="completed study"):
        manuscript_text(study)
    study.execute(driver)
    study.synthesize(driver)
    draft = manuscript_text(study)
    assert "<img>" not in draft and "\n# injected" not in draft and "[click](" not in draft
    assert "original baseline" in draft
    if fail:
        assert "No effect is estimated" in draft and "Inconclusive" in draft
        assert "| Final seed |" not in draft
    else:
        assert "Not supported" in draft and "| Final seed |" in draft
        assert draft.count("| +0") == 2
