import json
import sys
import time

import pytest

from agentic_research.core import Campaign, _lock
from agentic_research.contracts import strict_loads
from agentic_research.process import ProcessCleanupError, run_process


EVALUATOR = '''import argparse, importlib.util, json, math
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--candidate'); p.add_argument('--seed', type=int); p.add_argument('--output')
a = p.parse_args()
s = importlib.util.spec_from_file_location('candidate', a.candidate)
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
v = m.value()
correct = type(v) in (int, float) and math.isfinite(v)
Path(a.output).write_text(json.dumps(dict(correct=correct, score=v if correct else -1e9,
    rubrics={'good': correct and v >= 2}, metrics={'value': v if correct else -1e9})), encoding='utf-8')
'''


class Driver:
    name = "fixture"

    def __init__(self, scores=(2,), accepted=True):
        self.scores = scores
        self.accepted = accepted
        self.calls = []

    def respond(self, role, payload):
        self.calls.append((role, payload))
        assert "final_evaluator" not in payload["task"]
        assert "final_seeds" not in payload["task"]
        assert "final" not in payload
        if role == "ideate":
            return {"title": "A candidate", "hypothesis": "Score improves", "falsification": "Score does not improve",
                    "plan": ["Implement and evaluate"], "rubric_ids": ["good"]}
        if role == "implement":
            return {"source": f"def value():\n    return {self.scores[(payload['cycle'] - 1) % len(self.scores)]}\n"}
        return {"accepted": self.accepted, "rationale": "Checked evaluator evidence"}


@pytest.fixture
def task(tmp_path):
    source = tmp_path / "task"
    source.mkdir()
    (source / "baseline.py").write_text("def value():\n    return 1\n", encoding="utf-8")
    for name in ("search_evaluator", "final_evaluator"):
        (source / f"{name}.py").write_text(EVALUATOR, encoding="utf-8")
    spec = {"version": 1, "name": "fixture", "question": "Can score improve?", "baseline": "baseline.py",
            "search_evaluator": "search_evaluator.py", "final_evaluator": "final_evaluator.py",
            "search_seeds": [1, 2], "final_seeds": [101, 102], "rubrics": {"good": "Score at least two"},
            "direction": "maximize", "budget": {"cycles": 3, "agent_calls": 9, "search_evaluations": 8,
                                               "final_evaluations": 4}, "timeout_seconds": 5}

    def create(**changes):
        updated = {**spec, **changes}
        path = source / "task.json"
        path.write_text(json.dumps(updated), encoding="utf-8")
        return Campaign.create(path, tmp_path / "run")

    create.source = source
    return create


def test_search_finalization_and_frozen_selection(task):
    campaign = task()
    driver = Driver((2, 3, 1))
    state = campaign.run(driver)
    assert state["best"]["cycle"] == 2
    assert [c["promoted"] for c in state["cycles"]] == [True, True, False]
    assert state["baseline"]["search"]["score"] == 1
    assert state["cycles"][0]["contract_complete"]
    final = campaign.finalize()
    assert final["status"] == "complete"
    assert final["final"]["selected"]["score"] == 3
    assert final["final"]["baseline"]["score"] == 1
    assert final["used"] == {"agent_calls": 9, "search_evaluations": 8, "final_evaluations": 4}
    assert campaign.finalize() == final
    with pytest.raises(ValueError, match="sealed"):
        campaign.run(driver)
    assert campaign.audit()["ok"]


def test_incremental_resume_uses_existing_baseline_and_budgets(task):
    campaign = task()
    first = campaign.run(Driver(), cycles=1)
    assert first["status"] == "paused"
    assert first["used"]["search_evaluations"] == 4
    resumed = Campaign(campaign.run_dir)
    state = resumed.run(Driver((2, 3)), cycles=1)
    assert len(state["cycles"]) == 2
    assert state["used"]["search_evaluations"] == 6
    assert state["best"]["cycle"] == 2


@pytest.mark.parametrize("accepted,score,correct,promoted,complete", [
    (False, "2", True, False, False),
    (True, "float('nan')", False, False, False),
    (True, "1", True, False, False),
    (True, "1.5", True, True, False),
    (True, "2", True, True, True),
])
def test_correctness_review_completion_and_promotion_are_separate(task, accepted, score, correct, promoted, complete):
    campaign = task()
    state = campaign.run(Driver((score,), accepted), cycles=1)
    cycle = state["cycles"][0]
    assert cycle["search"]["correct"] is correct
    assert cycle["promoted"] is promoted
    assert cycle["contract_complete"] is complete


def test_baseline_correctness_blocks_agents(task):
    campaign = task()
    # Change the original input after creation: snapshots must remain independent.
    original = campaign.run_dir.parent / "task" / "baseline.py"
    original.write_text("raise RuntimeError('should not run')", encoding="utf-8")
    driver = Driver()
    assert campaign.run(driver, cycles=0)["baseline"]["search"]["correct"]
    assert driver.calls == []


def test_failed_evaluator_blocks_baseline_without_agent_calls(task):
    (task.source / "search_evaluator.py").write_text("raise RuntimeError('failure')", encoding="utf-8")
    campaign = task()
    driver = Driver()
    state = campaign.run(driver)
    assert state["status"] == "blocked"
    assert state["used"]["agent_calls"] == 0
    assert campaign.audit()["ok"]


def test_invalid_baseline_blocks_before_spending_agent_calls(task):
    (task.source / "baseline.py").write_text("def value(): return float('nan')", encoding="utf-8")
    campaign = task()
    state = campaign.run(Driver())
    assert state["status"] == "blocked"
    assert not state["baseline"]["search"]["correct"]
    assert state["used"]["agent_calls"] == 0


def test_targeted_rubrics_and_completion_without_improvement(task):
    (task.source / "baseline.py").write_text("def value(): return 2", encoding="utf-8")
    expanded = EVALUATOR.replace("'good': correct and v >= 2", "'good': correct and v >= 2, 'untargeted': False")
    (task.source / "search_evaluator.py").write_text(expanded, encoding="utf-8")
    campaign = task(rubrics={"good": "Score at least two", "untargeted": "Not targeted"})
    state = campaign.run(Driver(), cycles=1)
    assert state["cycles"][0]["contract_complete"]
    assert not state["cycles"][0]["promoted"]


def test_failure_evidence_retained_without_promotion(task):
    campaign = task()
    state = campaign.run(Driver(("1 / 0",)), cycles=1)
    assert state["cycles"][0]["status"] == "failed"
    assert state["best"]["cycle"] == 0
    assert any(path.endswith("stderr.log") for path in state["artifacts"])
    assert any(path.endswith("error.txt") for path in state["artifacts"])
    assert state["used"]["agent_calls"] == 2


def test_budget_preserves_required_review(task):
    campaign = task(budget={"cycles": 3, "agent_calls": 2, "search_evaluations": 8, "final_evaluations": 4})
    driver = Driver()
    state = campaign.run(driver)
    assert state["status"] == "limited"
    assert state["cycles"] == []
    assert driver.calls == []
    assert state["used"]["agent_calls"] == 0


def test_stop_prevents_baseline_and_future_calls(task):
    campaign = task()
    (campaign.run_dir / "STOP").write_text("", encoding="utf-8")
    state = campaign.run(Driver())
    assert state["status"] == "stopped"
    assert all(count == 0 for count in state["used"].values())


def test_uncertain_call_is_charged_and_never_replayed(task):
    campaign = task()

    class Crash(Driver):
        def respond(self, role, payload):
            raise KeyboardInterrupt("simulated process interruption")

    with pytest.raises(KeyboardInterrupt):
        campaign.run(Crash())
    before = campaign.status()
    assert before["pending"]["phase"] == "ideate"
    driver = Driver()
    recovered = Campaign(campaign.run_dir).run(driver)
    assert recovered["status"] == "interrupted"
    assert recovered["used"] == before["used"]
    assert driver.calls == []


def test_tampered_earlier_result_blocks_promotion_and_finalization(task):
    campaign = task()
    state = campaign.run(Driver(), cycles=1)
    result = state["baseline"]["search"]["evaluations"][0]["result"]
    (campaign.run_dir / result).write_text("{}", encoding="utf-8")
    assert not campaign.audit()["ok"]
    assert campaign.run(Driver())["status"] == "blocked"
    assert campaign.finalize()["status"] == "blocked"
    assert campaign.status()["used"]["final_evaluations"] == 0


def test_mutation_during_review_blocks_promotion(task):
    campaign = task()

    class Mutate(Driver):
        def respond(self, role, payload):
            result = super().respond(role, payload)
            if role == "review":
                path = campaign.run_dir / "cycles/1/candidate.py"
                path.write_text("def value(): return 999", encoding="utf-8")
            return result

    state = campaign.run(Mutate(), cycles=1)
    assert state["status"] == "blocked"
    assert state["best"]["cycle"] == 0


def test_final_budget_failure_seals_search_and_cannot_retry(task):
    campaign = task(budget={"cycles": 3, "agent_calls": 9, "search_evaluations": 8, "final_evaluations": 3})
    campaign.run(Driver(), cycles=1)
    state = campaign.finalize()
    assert state["status"] == "final_failed"
    assert state["sealed"]
    assert state["used"]["final_evaluations"] == 0
    assert campaign.finalize() == state
    with pytest.raises(ValueError, match="sealed"):
        campaign.run(Driver())


def test_os_lock_prevents_two_writers(task):
    campaign = task()
    with _lock(campaign.run_dir):
        with pytest.raises(RuntimeError, match="owns"):
            campaign.run(Driver())


@pytest.mark.parametrize("change", [
    {"final_seeds": [1]}, {"search_seeds": [True]}, {"search_seeds": [1, 1]},
    {"timeout_seconds": float("inf")}, {"rubrics": {}},
])
def test_invalid_contract_rejected_without_run_directory(task, change):
    with pytest.raises(ValueError):
        task(**change)


def test_process_capture_timeout_and_output_bound(tmp_path):
    result = run_process([sys.executable, "-c", "print(input())"], tmp_path, 5, stdin="hello\n")
    assert result["returncode"] == 0 and result["stdout"].splitlines() == ["hello"] and result["stderr"] == ""
    with pytest.raises(TimeoutError):
        run_process([sys.executable, "-c", "import time; time.sleep(10)"], tmp_path, .2)
    with pytest.raises(RuntimeError, match="output exceeded"):
        run_process([sys.executable, "-c", "print('x' * 2000000)"], tmp_path, 5)


@pytest.mark.parametrize("mode", ["timeout", "overflow", "success"])
def test_process_cleanup_terminates_descendants(tmp_path, mode):
    marker = tmp_path / "escaped.txt"
    child = "import time; from pathlib import Path; time.sleep(1); Path('escaped.txt').write_text('alive')"
    parent = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}]); "
    parent += "print('x'*2000000)" if mode == "overflow" else "time.sleep(10)" if mode == "timeout" else "pass"
    if mode == "success":
        assert run_process([sys.executable, "-c", parent], tmp_path, 5)["returncode"] == 0
    else:
        with pytest.raises(TimeoutError if mode == "timeout" else RuntimeError):
            run_process([sys.executable, "-c", parent], tmp_path, .25 if mode == "timeout" else 5)
    time.sleep(1.2)
    assert not marker.exists()


def test_missing_state_reports_file_error_not_attribute_error(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    with pytest.raises(FileNotFoundError):
        Campaign(tmp_path).run(Driver())


@pytest.mark.parametrize("source", ['{"correct":false,"correct":true}', '{"nested":{"score":0,"score":99}}', '{"score":NaN}', '{"score":1e999}'])
def test_strict_json_rejects_ambiguous_or_nonfinite_objects(source):
    with pytest.raises(ValueError):
        strict_loads(source)


def test_duplicate_evaluator_output_blocks_baseline(task):
    evaluator = '''import argparse
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--candidate');p.add_argument('--seed');p.add_argument('--output')
a=p.parse_args()
Path(a.output).write_text('{"correct":false,"correct":true,"score":99,"rubrics":{"good":true},"metrics":{}}')
'''
    (task.source / "search_evaluator.py").write_text(evaluator, encoding="utf-8")
    campaign = task()
    state = campaign.run(Driver())
    assert state["status"] == "blocked"
    assert "Duplicate JSON key" in state["error"]
    assert state["used"]["agent_calls"] == 0
    assert campaign.audit()["ok"]


def test_uncertain_cleanup_blocks_further_dispatch(task):
    campaign = task()

    class Uncertain(Driver):
        def respond(self, role, payload):
            self.calls.append((role, payload))
            raise ProcessCleanupError("fixture cleanup uncertainty")

    driver = Uncertain()
    state = campaign.run(driver)
    assert state["status"] == "blocked"
    assert len(driver.calls) == 1


def test_failed_final_execution_is_sealed_and_never_repeated(task):
    (task.source / "final_evaluator.py").write_text("raise RuntimeError('final failure')", encoding="utf-8")
    campaign = task()
    campaign.run(Driver(), cycles=1)
    state = campaign.finalize()
    assert state["sealed"] and state["status"] == "final_failed"
    assert state["used"]["final_evaluations"] == 1
    assert Campaign(campaign.run_dir).finalize() == state


def test_uncertain_final_execution_is_not_replayed(task, monkeypatch):
    import agentic_research.core as core

    campaign = task()
    campaign.run(Driver(), cycles=1)

    def crash(*args, **kwargs):
        raise KeyboardInterrupt("simulated final process interruption")

    monkeypatch.setattr(core, "run_process", crash)
    with pytest.raises(KeyboardInterrupt):
        campaign.finalize()
    assert campaign.status()["pending"]["resource"] == "final_evaluations"
    state = Campaign(campaign.run_dir).finalize()
    assert state["sealed"] and state["status"] == "interrupted"
    assert state["used"]["final_evaluations"] == 1
