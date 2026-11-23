"""Real JSON-command integration across the complete study lifecycle."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


PACKAGE = Path(__file__).resolve().parents[1] / "src"
BRIEF = PACKAGE / "agentic_research/fixtures/study-brief.json"


def cli(*args):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(PACKAGE)
    return subprocess.run([sys.executable, "-m", "agentic_research", *map(str, args)],
                          env=environment, capture_output=True, text=True, timeout=90)


@pytest.mark.parametrize("command", ["study-plan", "study-execute", "study-synthesize"])
def test_study_commands_require_explicit_trusted_execution(command, tmp_path):
    result = cli(command, tmp_path, "--agent-command", json.dumps([sys.executable, "must-not-run.py"]))
    assert result.returncode == 2
    assert "--allow-execution" in result.stderr
    assert not list(tmp_path.iterdir())


def test_command_adapter_runs_all_research_phases_and_keeps_final_inputs_out_of_search(tmp_path):
    script = tmp_path / "study adapter.py"
    script.write_text(
        "import json, sys\n"
        f"sys.path.insert(0, {str(PACKAGE)!r})\n"
        "from agentic_research.research_demo import ScriptedStudyDriver\n"
        "request = json.load(sys.stdin)\n"
        "role, payload = request['role'], request['payload']\n"
        "if role in ('ideate', 'implement', 'review'):\n"
        "    assert 'final_seeds' not in payload['task']\n"
        "    assert 'final_evaluator' not in payload['task']\n"
        "    assert payload['research_context']['hypotheses'][0]['id'] == 'H1'\n"
        "    assert 'task' not in payload['research_context']['experiment']\n"
        "    assert 'sources' not in payload['research_context']['experiment']\n"
        "if role == 'synthesis':\n"
        "    experiment = payload['documents']['design']['experiments'][0]\n"
        "    assert 'final_seeds' not in experiment['task']\n"
        "    assert 'final_evaluator' not in experiment['sources']\n"
        "    assert payload['evidence']['experiments'][0]['status'] == 'complete'\n"
        "print(json.dumps(ScriptedStudyDriver().respond(role, payload)))\n", encoding="utf-8")
    argv = json.dumps([sys.executable, str(script)])
    directory = tmp_path / "study"
    result = cli("study-init", "--brief", BRIEF, "--study-dir", directory)
    assert result.returncode == 0, result.stderr
    result = cli("study-plan", directory, "--agent-command", argv, "--allow-execution", "--stages", "2")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "paused"
    for command, expected in [("study-plan", "planned"), ("study-execute", "awaiting_synthesis"),
                              ("study-synthesize", "complete")]:
        result = cli(command, directory, "--agent-command", argv, "--allow-execution")
        assert result.returncode == 0, result.stderr
        state = json.loads(result.stdout)
        assert state["status"] == expected, state.get("error")
    assert state["documents"]["synthesis"]["answers"][0]["verdict"] == "supported"
    before = (directory / "state.json").read_bytes()
    for command in ("study-plan", "study-execute", "study-synthesize"):
        result = cli(command, directory, "--agent-command", argv, "--allow-execution")
        assert result.returncode == 0, result.stderr
        assert (directory / "state.json").read_bytes() == before
    assert json.loads(cli("study-audit", directory).stdout)["ok"]
    report = cli("study-report", directory)
    assert report.returncode == 0, report.stderr
    assert (directory / "study-report.html").exists()
    assert (directory / "experiments/location_comparison/run/report.html").exists()
