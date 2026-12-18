"""End-to-end, abstention and failure cases for the screened research command."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from agentic_research.agenda import tally
from agentic_research.cli import main
from agentic_research.core import _load
from agentic_research.pipeline import ReplayPanel, check_workload, limits, research
from agentic_research.study import Study
from agentic_research.taste import taste_inputs


def replay_inputs():
    brief, driver = taste_inputs()
    return brief, ReplayPanel(driver)


def test_demo_reports_negative_evidence_and_freezes_inputs(tmp_path, capsys):
    path = tmp_path / "test run"
    assert main(["research", "--demo", "--directory", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["selected"] == "RQ1" and result["agenda_calls"] == 4
    assert result["answers"][0]["verdict"] == "not_supported"
    assert "8.59%" in Path(result["manuscript"]).read_text(encoding="utf-8")
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "Judge 3" in html and 'href="manuscript.md"' in html and "Not supported" in html
    assert Study(path).audit()["ok"]
    assert main(["research", "--demo", "--directory", str(path)]) == 1
    assert "new or empty" in capsys.readouterr().err
    (path / "agenda/decision.json").write_text("{}", encoding="utf-8")
    assert not Study(path).audit()["ok"]


def test_rotated_blind_packets_and_resume(tmp_path):
    brief, adapter = replay_inputs()
    state, _ = research(tmp_path, adapter, brief=brief, bounds=limits(4))
    assert state["status"] == "planned" and state["execution"] is None
    assert not (tmp_path / "experiments/selection/run").exists()
    assert state["used"]["agent_calls"] == 5
    positions = {}
    for i in (1, 2, 3):
        packet = _load(tmp_path / f"agenda/judge-{i}-request.json")
        assert set(packet) == {"cards", "constraints", "instructions"}
        for slot, card in packet["cards"].items():
            assert "id" not in card and "source_ids" not in card
            positions.setdefault(card["question"], set()).add(slot)
    assert all(labels == set("ABC") for labels in positions.values())
    assert _load(tmp_path / "phases/design/request.json")["selected_card"]["id"] == "RQ1"
    wrong = ReplayPanel(taste_inputs("event")[1])
    with pytest.raises(ValueError, match="original"):
        research(tmp_path, wrong, execute=True)
    study = Study(tmp_path)
    from agentic_research.pipeline import PipelineDriver
    proxy = PipelineDriver(study, adapter, [], {})
    assert study.execute(proxy)["status"] == "awaiting_synthesis"
    evidence = (tmp_path / "evidence.json").read_bytes()
    (tmp_path / "STOP").touch()
    assert study.synthesize(proxy)["status"] == "stopped"
    (tmp_path / "STOP").unlink()
    assert research(tmp_path, adapter, execute=True)[0]["status"] == "complete"
    status = (tmp_path / "state.json").read_bytes()
    assert research(tmp_path, adapter, execute=True)[0]["status"] == "complete"
    assert (tmp_path / "state.json").read_bytes() == status
    assert (tmp_path / "evidence.json").read_bytes() == evidence
    assert study.audit()["ok"]


@pytest.mark.parametrize("mode", ["tie", "no_majority"])
def test_panel_can_abstain(mode):
    orders = ["ABC", "BCA", "CAB"]
    cards = [{"id": k} for k in "ABC"]
    votes = [{"ranking": list(order), "fund": list(order if mode == "tie" else order[0])}
             for order in orders]
    assert tally(cards, votes)["selected"] is None


@pytest.mark.parametrize("change,expected", [
    ("no_cards", "rejected"), ("unfunded", "rejected"), ("fabricated", "blocked"),
    ("repeat", "blocked"), ("bad_vote", "blocked"), ("bad_budget", "blocked"),
])
def test_invalid_and_abstaining_panels_never_execute(tmp_path, change, expected):
    brief, adapter = replay_inputs()
    respond = adapter.respond

    def inject(role, payload):
        result = respond(role, payload)
        if role == "agenda":
            if change == "no_cards":
                return {"cards": []}
            if change == "fabricated":
                result["cards"][1]["quote"] = "A fabricated statement"
            if change == "repeat":
                result["cards"][0]["question"] = result["cards"][1]["question"]
        if role == "judge":
            if change == "unfunded":
                result["fund"] = []
            if change == "bad_vote":
                result["ranking"] = ["A", "A", "C"]
        return result
    adapter.respond = inject
    state, _ = research(tmp_path, adapter, brief=brief, execute=True)
    assert state["status"] == expected
    assert not (tmp_path / "experiments").exists()
    assert not (tmp_path / "manuscript.md").exists()
    assert Study(tmp_path).audit()["ok"]


def test_limits_count_all_experiments_and_reserve_final():
    _, adapter = replay_inputs()
    design = adapter.respond("design", {})
    check_workload(design, limits(4, 26))
    with pytest.raises(ValueError, match="exceed"):
        check_workload(design, limits(4, 25))
    repeated = deepcopy(design)
    repeated["experiments"] *= 2
    with pytest.raises(ValueError, match="exceed"):
        check_workload(repeated, limits(7, 52))
    design["experiments"][0]["task"]["budget"]["final_evaluations"] = 0
    with pytest.raises(ValueError, match="Insufficient"):
        check_workload(design, limits(4))


def test_no_experiments_when_synthesis_unaffordable(tmp_path):
    brief, adapter = replay_inputs()
    doc = _load(brief)
    doc["budget"]["agent_calls"] = 5
    doc["sources"][0]["path"] = str(brief.parent / doc["sources"][0]["path"])
    local = tmp_path / "input.json"
    local.write_text(json.dumps(doc), encoding="utf-8")
    path = tmp_path / "study"
    with pytest.raises(ValueError, match="six Study calls"):
        research(path, adapter, brief=local, execute=True, bounds=limits(4))
    assert not (path / "experiments/selection/run").exists()


def test_no_promotion_and_no_inherited_secrets(tmp_path, monkeypatch):
    brief, adapter = replay_inputs()
    original = adapter.respond
    monkeypatch.setenv("UNRELATED_SECRET", "private")
    def respond(role, payload):
        result = original(role, payload)
        if role == "design":
            sources = result["experiments"][0]["sources"]
            for field in ("search_evaluator", "final_evaluator"):
                sources[field] = 'import os\nassert "UNRELATED_SECRET" not in os.environ\n' + sources[field]
        if role == "review":
            result["accepted"] = False
        return result
    adapter.respond = respond
    # A scripted driver returning a decisive finding on baseline vs itself must be blocked.
    state, _ = research(tmp_path, adapter, brief=brief, execute=True, bounds=limits(4, patience=1))
    run = _load(tmp_path / "experiments/selection/run/state.json")
    assert len(run["cycles"]) == 1 and run["stop_reason"] and run["sealed"]
    assert run["final"]["selected"]["correct"]
    assert not _load(tmp_path / "phases/synthesis/request.json")["search_summary"]["selection"]["distinct_candidate"]
    assert state["status"] == "blocked" and "self-comparison" in state["error"]


@pytest.mark.parametrize("extra", [
    ["--agent-command", '["should-not-start"]', "--brief", "invalid"],
    ["--topic", "test", "--model", "local"], ["--demo", "--model", "unused"],
    ["--brief", "invalid", "--codex"], ["--resume", "--model", "local"],
])
def test_invalid_invocations_do_not_start(tmp_path, extra):
    path = tmp_path / "test"
    assert main(["research", "--directory", str(path), *extra]) == 1
    assert not path.exists()


@pytest.mark.parametrize("phase", ["literature", "gap"])
def test_cli_explains_revision_without_dispatching_experiments(tmp_path, capsys, monkeypatch, phase):
    from agentic_research import research_cli

    brief, adapter = replay_inputs()
    original = adapter.respond

    def respond(role, payload):
        result = original(role, payload)
        if role == phase:
            if phase == "literature":
                result.update(coverage="insufficient", coverage_limits=["No controlled comparisons"])
            else:
                result.update(decision="revise", rationale="Specify the outcome before testing")
        return result

    adapter.respond = respond
    monkeypatch.setattr(research_cli, "_drivers", lambda args: (adapter, []))
    run = tmp_path / "study"
    assert main(["research", "--brief", str(brief), "--directory", str(run)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "revision_required" and output["question"]
    assert output["suggested_queries"] and output["reason"] == (
        "No controlled comparisons" if phase == "literature" else "Specify the outcome before testing")
    assert not (run / "experiments").exists()
    html = Path(output["report"]).read_text(encoding="utf-8")
    assert '<details open>' in html and 'href="#source-rtaste"' in html


@pytest.mark.parametrize("file", ["search_evaluator", "final_evaluator"])
@pytest.mark.parametrize("output", ['{"score": 1.0}', 'dict(score=1)'])
def test_numeric_example_copied_as_evaluator_score_is_blocked(file, output):
    _, adapter = replay_inputs()
    design = adapter.respond("design", {})
    sources = design["experiments"][0]["sources"]
    sources[file] = f"score = hits / trials\nreport = {output}\n"
    with pytest.raises(ValueError, match="literal scores"):
        check_workload(design, limits(4))
    sources[file] += 'if valid:\n    report = {"score": score}\n'
    check_workload(design, limits(4))


def test_design_note_is_retained_and_scoped_to_design(tmp_path):
    brief, adapter = replay_inputs()
    note = "Match the number of observations in each arm."
    state, _ = research(tmp_path, adapter, brief=brief, design_note=note, bounds=limits(4))
    assert state["status"] == "planned"
    assert _load(tmp_path / "agenda/config.json")["design_note"] == note
    assert _load(tmp_path / "phases/design/request.json")["design_note"] == note
    for name in ["agenda/proposal-request.json", "agenda/judge-1-request.json", "phases/proposal/request.json"]:
        assert note not in (tmp_path / name).read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="design note"):
        research(tmp_path / "invalid", adapter, brief=brief, design_note="  ")
