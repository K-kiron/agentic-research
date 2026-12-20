"""Local integration checks for orchestration and evidence, not research quality."""

from contextlib import contextmanager
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import unquote

import pytest

from agentic_research.core import Campaign
from agentic_research.demo import run_demo
from agentic_research.drivers import CommandDriver, ScriptedDemoDriver
from agentic_research.report import render_report


PACKAGE = Path(__file__).resolve().parents[1] / "src" / "agentic_research"


def make_task(directory, **updates):
    directory.mkdir()
    for name in ("baseline.py", "search_evaluator.py", "final_evaluator.py"):
        shutil.copyfile(PACKAGE / "fixtures" / name, directory / name)
    spec = json.loads((PACKAGE / "fixtures" / "task.json").read_text(encoding="utf-8"))
    spec.update(updates)
    path = directory / "task.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    return path


def cli(*args):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(PACKAGE.parent) + os.pathsep + environment.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "agentic_research", *map(str, args)],
        capture_output=True, text=True, timeout=30, env=environment,
    )


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs.extend(unquote(value) for key, value in attrs if key == "href")


@pytest.fixture(scope="module")
def completed_demo(tmp_path_factory):
    directory = tmp_path_factory.mktemp("offline-demo") / "experiment"
    state, report = run_demo(directory)
    return Campaign(directory / "run"), state, report


def test_bundled_offline_demo_retains_failed_and_nonimproving_controls(completed_demo):
    campaign, state, report = completed_demo
    assert state["status"] == "complete"
    assert "scripted" in state["driver"]
    assert "no model calls" in state["driver"]
    assert state["used"] == {"agent_calls": 9, "search_evaluations": 8, "final_evaluations": 4}
    invalid, robust, mean_control = state["cycles"]
    assert invalid["search"]["correct"] is False
    assert invalid["review"]["accepted"] is False
    assert invalid["promoted"] is False
    assert robust["search"]["correct"] is True
    assert robust["contract_complete"] is True
    assert robust["promoted"] is True
    assert mean_control["search"]["correct"] is True
    assert mean_control["review"]["accepted"] is True
    assert mean_control["promoted"] is False
    assert state["best"]["cycle"] == robust["id"]
    assert state["final"]["selected_sha256"] == robust["sha256"]
    assert state["final"]["selected"]["score"] > state["final"]["baseline"]["score"]
    assert report == campaign.run_dir / "report.html"
    assert campaign.audit() == {"ok": True, "errors": []}


def test_final_observations_link_to_the_hashed_evaluator_results(completed_demo):
    campaign, state, report = completed_demo
    claims = json.loads((campaign.run_dir / "claims.json").read_text(encoding="utf-8"))
    summaries = {
        "search_baseline": state["baseline"]["search"],
        "final_baseline": state["final"]["baseline"],
        "final_selected": state["final"]["selected"],
    }
    assert {claim["id"] for claim in claims} == set(summaries)
    links = Links()
    links.feed(report.read_text(encoding="utf-8"))
    for claim in claims:
        summary = summaries[claim["id"]]
        assert claim["value"] == summary["score"]
        assert claim["correct"] == summary["correct"]
        assert len(claim["evidence"]) == 2
        scores = []
        for evidence in claim["evidence"]:
            path = campaign.run_dir / evidence["path"]
            assert path.resolve().is_relative_to(campaign.run_dir)
            content = path.read_bytes()
            assert hashlib.sha256(content).hexdigest() == evidence["sha256"]
            result = json.loads(content)
            scores.append(result["score"])
            assert result["score"] == pytest.approx(-result["metrics"]["mean_absolute_error"])
            assert result["metrics"]["trials"] == 30
            if claim["id"].startswith("final_"):
                assert evidence["path"] in links.hrefs
                assert "/final/" in evidence["path"]
        assert claim["value"] == pytest.approx(sum(scores) / len(scores))


@pytest.fixture
def copied_demo(completed_demo, tmp_path):
    campaign, _, _ = completed_demo
    return Campaign(shutil.copytree(campaign.run_dir, tmp_path / "run"))


def assert_audit_and_report_reject(campaign, state, context, field):
    campaign.state_path.write_text(json.dumps(state), encoding="utf-8")
    reports = {name: (campaign.run_dir / name).read_bytes() for name in ("report.html", "claims.json")}

    audit = campaign.audit()
    assert audit["ok"] is False, audit
    assert any(context in error and field in error.lower() for error in audit["errors"]), audit
    with pytest.raises(ValueError, match="Cannot report changed evidence"):
        render_report(campaign)
    for name, existing in reports.items():
        assert (campaign.run_dir / name).read_bytes() == existing


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("score", 42),
        ("correct", False),
        ("correct", 1),
        ("rubrics", {"finite": True, "robust": False}),
        ("rubrics", {"finite": True, "robust": 1}),
    ],
    ids=["wrong-score", "wrong-correctness", "numeric-correctness", "wrong-rubric", "numeric-rubric"],
)
def test_audit_replays_summary_fields_from_retained_results(copied_demo, field, value):
    state = copied_demo.status()
    state["final"]["selected"][field] = value
    assert_audit_and_report_reject(copied_demo, state, "final/selected", field)


@pytest.mark.parametrize(
    ("change", "field"),
    [("phase", "path"), ("candidate", "path"), ("seed", "seed"), ("hash", "digest"), ("missing", "seed")],
)
def test_audit_binds_each_declared_seed_to_its_result(copied_demo, change, field):
    state = copied_demo.status()
    evaluations = state["final"]["selected"]["evaluations"]
    if change in ("phase", "candidate"):
        other = (state["baseline"]["search"] if change == "phase" else state["final"]["baseline"])
        result = other["evaluations"][0]
        evaluations[0].update(result=result["result"], result_sha256=result["result_sha256"])
    elif change == "seed":
        evaluations[0]["seed"] = evaluations[1]["seed"]
    elif change == "hash":
        evaluations[0]["result_sha256"] = "0" * 64
    elif change == "missing":
        evaluations.pop()
    assert_audit_and_report_reject(copied_demo, state, "final/selected", field)


def test_audit_checks_cached_selected_search_score(copied_demo):
    state = copied_demo.status()
    state["best"]["score"] = 42
    assert_audit_and_report_reject(copied_demo, state, f"search/cycle-{state['best']['cycle']}", "score")


def test_audit_checks_the_frozen_candidate_attributed_to_final_results(copied_demo):
    state = copied_demo.status()
    state["final"]["selected_sha256"] = state["baseline"]["sha256"]
    assert_audit_and_report_reject(copied_demo, state, "final/selected", "candidate")


def test_report_checks_the_state_snapshot_it_renders(copied_demo, monkeypatch):
    original = copied_demo.status()
    changed = copied_demo.status()
    changed["final"]["selected"]["score"] = 42
    snapshots = iter([changed])
    monkeypatch.setattr(copied_demo, "status", lambda: next(snapshots, original))

    with pytest.raises(ValueError, match="Cannot report changed evidence"):
        render_report(copied_demo)


def test_report_preserves_partial_final_evidence_without_an_aggregate(tmp_path):
    task = make_task(tmp_path / "task")
    final_source = task.parent / "final_evaluator.py"
    final_source.write_text(
        final_source.read_text(encoding="utf-8") + "\n"
        "    if Path(args.output).parent.parent.name == 'selected' and args.seed == 202:\n"
        "        Path(args.output).write_text('malformed result', encoding='utf-8')\n",
        encoding="utf-8",
    )
    campaign = Campaign.create(task, tmp_path / "run")
    campaign.run(ScriptedDemoDriver(), cycles=0)

    state = campaign.finalize()
    assert state["status"] == "final_failed"
    assert state["final"]["baseline"] is not None
    assert state["final"]["selected"] is None
    assert campaign.audit() == {"ok": True, "errors": []}
    report = render_report(campaign)
    links = Links()
    links.feed(report.read_text(encoding="utf-8"))
    assert "evaluations/final/selected/101/result.json" in links.hrefs
    assert "evaluations/final/selected/202/result.json" in links.hrefs
    claims = json.loads((campaign.run_dir / "claims.json").read_text(encoding="utf-8"))
    assert {claim["id"] for claim in claims} == {"search_baseline", "final_baseline"}


def test_command_driver_transmits_json_stdin_without_shell_interpretation(tmp_path):
    script = tmp_path / "agent with spaces.py"
    script.write_text(
        "import json, pathlib, sys\n"
        "request = json.load(sys.stdin)\n"
        "print(json.dumps({'request': request, 'argument': sys.argv[1], 'cwd': str(pathlib.Path.cwd())}))\n",
        encoding="utf-8",
    )
    literal_argument = "literal ; & $(never-execute)"
    payload = {"question": "Unicode: 污染", "nested": {"score": 0.5}, "list": [1, False]}
    response = CommandDriver([sys.executable, str(script), literal_argument], timeout=5).respond("ideate", payload)
    assert response["request"] == {"protocol_version": 1, "role": "ideate", "payload": payload}
    assert response["argument"] == literal_argument
    assert Path(response["cwd"]) != tmp_path
    assert not Path(response["cwd"]).exists()


@pytest.mark.parametrize(
    ("program", "error", "message"),
    [
        ("import sys; sys.exit(7)", RuntimeError, "exited with code 7"),
        ("print('not json')", ValueError, None),
        ("print('[]')", ValueError, "JSON object"),
        ("print('{}\\n{}')", ValueError, None),
        ('print(\'{"accepted":false,"accepted":true}\')', ValueError, "Duplicate"),
        ('print(\'{"nested":{"value":1,"value":2}}\')', ValueError, "Duplicate"),
        ('print(\'{"score":NaN}\')', ValueError, "Nonfinite"),
    ],
)
def test_command_driver_refuses_nonzero_or_malformed_responses(program, error, message):
    with pytest.raises(error, match=message):
        CommandDriver([sys.executable, "-c", program], timeout=5).respond("ideate", {})


def test_command_driver_validates_response_when_child_exits_before_stdin_write(monkeypatch):
    popen = subprocess.Popen

    @contextmanager
    def delayed_stdin(child, pipe):
        with pipe:
            # Ensure the child's read end is closed before the writer can flush.
            child.wait(timeout=5)
            yield pipe

    def spawn(*args, **kwargs):
        child = popen(*args, **kwargs)
        child.stdin = delayed_stdin(child, child.stdin)
        return child

    monkeypatch.setattr(subprocess, "Popen", spawn)
    program = 'print(\'{"nested":{"value":1,"value":2}}\')'
    with pytest.raises(ValueError, match="Duplicate"):
        CommandDriver([sys.executable, "-c", program], timeout=5).respond("ideate", {})


def test_cli_requires_execution_opt_in_and_runs_a_local_protocol_agent(tmp_path):
    task = make_task(tmp_path / "task")
    run_dir = tmp_path / "run"
    agent = tmp_path / "agent.py"
    marker = tmp_path / "agent-called"
    agent.write_text(
        "import json, pathlib, sys\n"
        "request = json.load(sys.stdin)\n"
        "pathlib.Path(sys.argv[1]).write_text('called', encoding='utf-8')\n"
        "role = request['role']\n"
        "if role == 'ideate':\n"
        "    response = {'title': 'Median', 'hypothesis': 'Median resists contamination.', "
        "'falsification': 'The error does not fall.', 'plan': ['Use the median.'], "
        "'rubric_ids': list(request['payload']['task']['rubrics'])}\n"
        "elif role == 'implement':\n"
        "    response = {'source': 'from statistics import median\\ndef estimate(values):\\n    return median(values)\\n'}\n"
        "else:\n"
        "    response = {'accepted': True, 'rationale': 'Local protocol fixture.'}\n"
        "print(json.dumps(response))\n",
        encoding="utf-8",
    )
    command = json.dumps([sys.executable, str(agent), str(marker)])
    initialized = cli("init", "--task", task, "--run-dir", run_dir)
    assert initialized.returncode == 0, initialized.stderr
    assert json.loads(initialized.stdout)["status"] == "ready"
    before = (run_dir / "state.json").read_bytes()
    denied_run = cli("run", run_dir, "--agent-command", command, "--cycles", 1)
    denied_final = cli("finalize", run_dir)
    for denied in (denied_run, denied_final):
        assert denied.returncode != 0
        assert "--allow-execution" in denied.stderr
    assert (run_dir / "state.json").read_bytes() == before
    assert not marker.exists()
    executed = cli("run", run_dir, "--agent-command", command, "--cycles", 1, "--allow-execution")
    assert executed.returncode == 0, executed.stderr
    state = json.loads(executed.stdout)
    assert marker.read_text(encoding="utf-8") == "called"
    assert state["used"]["agent_calls"] == 3
    assert len(state["cycles"]) == 1
    assert state["cycles"][0]["promoted"] is True
    finalized = cli("finalize", run_dir, "--allow-execution")
    assert finalized.returncode == 0, finalized.stderr
    assert json.loads(finalized.stdout)["status"] == "complete"


def test_report_escapes_task_and_driver_text(tmp_path):
    hostile = '<script>alert("example")</script>'
    task = make_task(tmp_path / "task", name=hostile, question=hostile)
    campaign = Campaign.create(task, tmp_path / "run")

    class TextDriver(ScriptedDemoDriver):
        def respond(self, role, payload):
            response = super().respond(role, payload)
            if role == "ideate":
                response.update(title=hostile, hypothesis=hostile, falsification=hostile)
            elif role == "review":
                response["rationale"] = hostile
            return response

    campaign.run(TextDriver(), cycles=1)
    content = render_report(campaign).read_text(encoding="utf-8")
    assert hostile not in content
    assert content.count(html.escape(hostile)) >= 7


@pytest.mark.parametrize("artifact_kind", ["candidate", "result"])
def test_report_refuses_changed_candidate_or_measurement(tmp_path, artifact_kind):
    campaign = Campaign.create(make_task(tmp_path / "task"), tmp_path / "run")
    state = campaign.run(ScriptedDemoDriver(), cycles=0)
    if artifact_kind == "candidate":
        relative = state["baseline"]["candidate"]
    else:
        relative = state["baseline"]["search"]["evaluations"][0]["result"]
    artifact = campaign.run_dir / relative
    artifact.write_bytes(artifact.read_bytes() + b"\n")
    assert campaign.audit()["ok"] is False
    with pytest.raises(ValueError, match="Cannot report changed evidence"):
        render_report(campaign)
    assert not (campaign.run_dir / "report.html").exists()
    assert not (campaign.run_dir / "claims.json").exists()


def test_resuming_with_changed_command_is_blocked_before_dispatch(tmp_path):
    campaign = Campaign.create(make_task(tmp_path / "task"), tmp_path / "run")
    first = CommandDriver([sys.executable, "-c", "raise RuntimeError('must not execute')"])
    state = campaign.run(first, cycles=0)
    second = CommandDriver([sys.executable, "-c", "raise RuntimeError('must not execute either')"])
    assert first.name != second.name
    assert first.name == CommandDriver(first.argv).name
    assert first.name != CommandDriver(first.argv, timeout=10).name
    resumed = Campaign(campaign.run_dir).run(second, cycles=1)
    assert resumed["status"] == "blocked"
    assert resumed["used"] == state["used"]
    assert resumed["used"]["agent_calls"] == 0
    assert "change drivers" in resumed["error"]


def test_report_discloses_invalid_final_scores(tmp_path):
    task = make_task(tmp_path / "task")
    final_source = task.parent / "final_evaluator.py"
    final_source.write_text(
        final_source.read_text(encoding="utf-8").replace('"correct": True', '"correct": False'),
        encoding="utf-8",
    )
    campaign = Campaign.create(task, tmp_path / "run")
    campaign.run(ScriptedDemoDriver(), cycles=0)
    state = campaign.finalize()
    assert state["status"] == "complete"
    assert state["final"]["selected"]["correct"] is False
    content = render_report(campaign).read_text(encoding="utf-8")
    assert "Final correctness" in content
    assert "baseline = False" in content
    assert "selected = False" in content
    assert "disqualifies" in content
