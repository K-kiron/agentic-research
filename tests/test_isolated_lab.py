"""Exercise PI decisions, repair, iteration and resume without a daemon or model keys."""

import json
from uuid import uuid4

import pytest

from agentic_research import experiment_environment as env
from agentic_research import isolated_runner, lab_protocol
from agentic_research.launcher import SetupError, _brief
from agentic_research.llm import ChatDriver
from agentic_research.workspace import Project
from agentic_research.workspace_decisions import review_decision, transition

ROUTES = dict(default="main", profiles=dict(main=dict(
    provider="compatible", model="reader", base_url="http://localhost:1234/v1",
    input_per_million=1, output_per_million=1, max_output_tokens=2000)))


def command(project, action, **kwargs):
    state = project.store.snapshot()
    body = dict(id=uuid4().hex, action=action, decision_id=state["decision"]["id"], **kwargs)
    receipt = project.store.command(body, transition)
    assert project.store.command(body, transition) == receipt
    return body


def resume(project):
    return Project(project.root, models=ROUTES, credentials={"main": ""})


def advance(project):
    for _ in range(15):
        state = project.store.snapshot()
        if state["status"] != "running":
            return state["lab"]
        project.advance()
    pytest.fail("No PI decision or terminal state")


@pytest.fixture
def lab(tmp_path, monkeypatch, request):
    kind = getattr(request, "param", "isolated")
    log = dict(calls=[], runs=[], image="local", sources=[], outcomes=[])

    def inspect():
        if not log["image"]:
            raise ValueError("no daemon")
        return dict(image_id=log["image"])

    def run(code, inputs, runtime):
        assert runtime == inspect()
        log["runs"].append((code, inputs["seeds"]))
        outcome = log["outcomes"].pop(0) if log["outcomes"] else "success"
        if outcome == "interrupt":
            raise TimeoutError
        rows = [dict(seed=s, baseline=3 if outcome == "drift" else 2, candidate=1) for s in inputs["seeds"]]
        failed = outcome == "crash"
        return dict(ok=not failed, stderr="line 2" if failed else "", exit_code=1 if failed else 0,
                    error="exit" if failed else None, elapsed_ms=23,
                    stdout="oops" if outcome == "invalid" else json.dumps(dict(observations=rows)))

    def respond(driver, system, request):
        role, data = request["role"], request["payload"]
        assert "experiment schema" in system and "research_strategy" in data
        assert data["selected_card"]["id"] == "RQ1"
        driver.usage.update(requests=1, prompt_tokens=100, completion_tokens=20, reported_requests=1)
        log["calls"].append(data)
        if role == "design":
            if data["experiment_task"].endswith("-search"):
                return dict(models=["tiny"], datasets=["stories"], rationale="short narrative")
            if data["experiment_task"].endswith("-choose"):
                return dict(model=log.get("select", "test/tiny"), dataset="demo/stories",
                            filename="part/eval.txt", packages=["torch", "transformers", "extra-pkg"],
                            device="cpu", rationale="Use local data")
            if data["experiment_task"].startswith("environment-"):
                assert "iris" in data["catalog"]["datasets"]
                return dict(packages=["numpy"], model=None, dataset="iris", device="cpu", rationale="measure")
            assert data["references"]["local"]["text"] == "queue"
            plan = dict(applicable=not log.get("unsupported"), hypothesis="H", method="M", controls="C",
                        limits="L", metric="waiting", unit="s", direction="lower", threshold=0.5,
                        parameters=dict(rate=2), samples=8)
            assert "sensitivity" in data["instructions"] and "require_agreement" in data["instructions"]
            if kind in ("configured", "hub"):
                plan.update(threshold=0, analysis=dict(test="sign", unit="one record", rationale="win rate",
                            alpha=0.05, sensitivity=dict(test="sign", alpha=0.01), rule="require_agreement"))
            else:
                plan["analysis"] = dict(test="paired_bootstrap", unit="one seed", rationale="paired mean",
                                        alpha=0.05, resamples=1100, seed=83, rule="require_agreement",
                                        sensitivity=dict(test="paired_bootstrap", alpha=0.05,
                                                         resamples=1500, seed=84))
            if "analysis" in log:
                plan["analysis"] = log["analysis"]
            if "parameters" in log:
                plan["parameters"] = log["parameters"]
            return plan
        if role == "implement":
            return dict(source=log["sources"].pop(0) if log["sources"] else f"print({len(log['calls'])})")
        if role == "review":
            return dict(analysis="review", next_step="validate")
        assert role == "synthesis" and data["measurements"]["verdict"] == log.get("expected", "supported")
        return dict(finding="finding", limitations="limitations", next_step="proposal")

    monkeypatch.setattr(lab_protocol, "available", lambda: pytest.fail("specialized dependency"))
    monkeypatch.setattr(isolated_runner, "inspect_runtime", inspect)
    monkeypatch.setattr(isolated_runner, "run_program", run)
    monkeypatch.setattr(ChatDriver, "complete_json", respond)
    source = dict(title="queues", url="https://example.org/paper", text="queue")
    brief = _brief(tmp_path / "inputs", dict(topic="queues", source=source, agent_calls=12))
    project = Project(tmp_path / "live", brief=brief, team=True, models=ROUTES,
                      credentials={"main": ""}, cap=2_000_000)
    assert project.enrich(project.store.snapshot())["isolated_available"]
    command(project, "launch", team=project.store.snapshot()["team"], team_version=1)
    cards = [dict(id="RQ1", question="Waiting time?", source_ids=["local"])]
    project.panel._save("v1/cards", cards)
    project.panel._save("v1/panel", dict(ballots=[]))
    project.store.publish("review.completed", "ready", patch=dict(
        status="waiting", cards=cards, work="review", stage="review",
        decision=review_decision(False, None, team=True)))
    with pytest.raises(ValueError):
        command(project, "select", choice="RQ1", experiment="host")
    command(project, "select", choice="RQ1", experiment=kind)
    return project, log


@pytest.mark.parametrize("lab", ["configured"], indirect=True)
def test_resources_to_sealed_test(lab, monkeypatch):
    project, log = lab
    requests = []
    records = {k: [f"{k}{i}" for i in range(8)] for k in ("dev", "final")}

    def provision(directory, spec, approved, emit):
        assert approved == env.resources(spec)
        requests.append(spec)
        emit("checking")
        if len(requests) == 1:
            raise ValueError("installation failed")
        return dict(image="Linux", gpu=None, environment=spec, limits=approved["limits"],
                    resources=env.digest(approved))

    def execute(code, inputs, runtime):
        assert runtime["environment"] == requests[-1]
        assert inputs["records"] == records["dev" if len(log["runs"]) < 2 else "final"]
        return isolated_runner.run_program(code, inputs, {"image_id": "local"})

    monkeypatch.setattr(env, "provision", provision)
    monkeypatch.setattr(env.data, "partition", lambda *args: records)
    monkeypatch.setattr(env, "run_program", execute)
    log["outcomes"] = ["crash", "success"]
    assert advance(project)["phase"] == "resources"
    with pytest.raises(ValueError):
        command(project, "pilot")
    assert not requests and not log["runs"]
    command(project, "provision")
    assert advance(project)["phase"] == "resources" and not log["runs"]
    command(project, "provision", reason="two-sided, exact ties")
    assert advance(project)["phase"] == "protocol" and not log["runs"]
    command(project, "pilot")
    project = resume(project)
    state = advance(project)
    assert state["phase"] == "lock" and len(log["runs"]) == 2
    assert state["attempts"][-1]["summary"]["p_value"] is None
    assert log["calls"][-1]["execution"]["elapsed_ms"] == 23
    prior = log["calls"][-1]["pi_feedback"]
    assert prior[-2]["reason"] == "two-sided, exact ties"
    assert prior[-1]["action"] == "pilot"
    assert "final0" not in json.dumps(log["calls"])
    command(project, "seal")
    project = resume(project)
    result = advance(project)["result"]
    decisions = log["calls"][-1]["pi_feedback"]
    assert decisions[:-1] == prior and decisions[-1]["action"] == "seal"
    assert decisions[-1]["protocol"] == prior[-1]["protocol"]
    assert result["test"] == "sign" and result["p_value"] == 2/256
    assert result["primary"]["alpha"] == 0.05 and result["sensitivity"]["alpha"] == 0.01
    assert result["agreement"] and result["rule"] == "require_agreement"
    with pytest.raises(ValueError):
        command(project, "seal")
    command(project, "finish")
    advance(project)
    assert len(requests) == 2 and len(log["runs"]) == 3
    assert "review/lab/environment-1.json" in project.reports()
    assert project.study.audit()["ok"]


@pytest.mark.parametrize("lab", ["configured"], indirect=True)
def test_resource_change_requires_new_decision(lab, monkeypatch):
    project, log = lab
    assert advance(project)["phase"] == "resources"
    monkeypatch.setattr(env, "_policy", lambda: "changed")
    with pytest.raises(ValueError, match="策略"):
        command(project, "provision")
    command(project, "redesign", reason="review changes")
    assert advance(project)["resources"]["policy"] == "changed"
    assert log["calls"][-1]["pi_feedback"][-1]["reason"] == "review changes"
    assert not log["runs"]


def test_repair_iteration_and_frozen_holdout(lab):
    project, log = lab
    log["outcomes"] = ["crash", "invalid", "success", "drift"]
    assert advance(project)["phase"] == "protocol"
    assert not log["runs"]
    old = command(project, "pilot")
    state = advance(project)
    assert state["phase"] == "lock" and len(state["attempts"]) == 3
    assert log["calls"][2]["stderr"] == "line 2"
    assert log["calls"][3]["stdout"] == "oops"
    assert log["calls"][3]["previous_source"] == log["runs"][1][0]
    with pytest.raises(ValueError):
        project.store.command(dict(old, id="different"), transition)
    command(project, "iterate", reason="add assertions")
    project = resume(project)
    assert advance(project)["phase"] == "protocol"
    assert log["calls"][-1]["pi_feedback"] == "add assertions"
    assert log["calls"][-1]["measurements"]["effect"] == 1
    assert len(log["runs"]) == 3
    command(project, "pilot")
    state = advance(project)
    assert state["phase"] == "lock" and "Baseline" in state["attempts"][-2]["error"]
    assert log["calls"][-2]["original_baseline_source"] == log["runs"][2][0]
    assert log["calls"][-2]["pi_feedback"] == "add assertions"
    command(project, "seal")
    project = resume(project)
    project.advance()
    project = resume(project)
    assert advance(project)["result"]["verdict"] == "supported"
    assert len(log["runs"]) == 6
    assert log["runs"][-1][0] == log["runs"][-2][0]
    assert all(s == log["runs"][0][1] for _, s in log["runs"][:-1])
    assert set(log["runs"][0][1]).isdisjoint(log["runs"][-1][1])
    assert all("seeds" not in payload and "split" not in payload for payload in log["calls"][:-1])
    with pytest.raises(ValueError):
        command(project, "iterate")
    command(project, "finish")
    advance(project)
    assert project.store.snapshot()["status"] == "complete"
    assert project.study.status()["used"]["agent_calls"] == len(log["calls"]) == 9
    assert project.study.audit()["ok"]
    final = "review/lab/final.json"
    project.reports()[final].write_text("{}")
    assert final not in project.reports()
    with pytest.raises(ValueError, match="evidence changed"):
        resume(project)


def test_environment_recheck_without_fallback(lab):
    project, log = lab
    log["image"] = None
    assert advance(project)["phase"] == "runtime" and not log["calls"]
    log["image"] = "local"
    command(project, "retry")
    advance(project)
    command(project, "pilot")
    log["image"] = "another"
    assert advance(project)["phase"] == "runtime" and not log["runs"]
    log["image"] = "local"
    command(project, "retry")
    assert advance(project)["phase"] == "lock" and len(log["runs"]) == 1


def test_stop_during_preflight_prevents_dispatch(lab, monkeypatch):
    project, log = lab
    advance(project)
    command(project, "pilot")
    advance(project)
    command(project, "seal")
    inspect = isolated_runner.inspect_runtime

    def stop():
        (project.root / "STOP").touch()
        return inspect()

    monkeypatch.setattr(isolated_runner, "inspect_runtime", stop)
    with pytest.raises(ValueError, match="STOP"):
        project.advance()
    assert len(log["runs"]) == 1 and project.panel._read("lab/final-started") is None


def test_repair_bound(lab):
    project, log = lab
    log["outcomes"] = ["crash"] * 4
    advance(project)
    command(project, "pilot")
    assert advance(project)["phase"] == "blocked"
    assert len(log["runs"]) == 3
    with pytest.raises(ValueError):
        command(project, "seal")
    command(project, "stop")
    assert project.store.snapshot()["status"] == "stopped"


def test_redesign_and_identical_program(lab):
    project, log = lab
    log["unsupported"] = True
    assert advance(project)["phase"] == "blocked" and len(log["calls"]) == 1
    log.update(unsupported=False, sources=["print(1)", "print(1)"], outcomes=["invalid"])
    command(project, "redesign", reason="use simulation")
    assert advance(project)["version"] == 2
    command(project, "pilot")
    assert advance(project)["phase"] == "blocked"
    assert len(log["runs"]) == 1


@pytest.mark.parametrize("failure", ["interrupt", "invalid", "crash"])
def test_no_second_holdout(lab, failure):
    project, log = lab
    advance(project)
    command(project, "pilot")
    advance(project)
    command(project, "seal")
    log["outcomes"] = [failure]
    if failure == "interrupt":
        with pytest.raises(TimeoutError):
            project.advance()
        with pytest.raises(ValueError, match="replay"):
            resume(project).advance()
    else:
        assert advance(project)["phase"] == "blocked"
        assert "review/lab/final.json" in project.reports()
        for action in ("seal", "iterate", "pilot", "retry"):
            with pytest.raises(ValueError):
                command(project, action)
    assert len(log["runs"]) == 2


def test_missing_check_blocks_new_measurements_before_coding(lab):
    project, log = lab
    log["analysis"] = dict(test="paired_t", unit="one seed", rationale="mean difference")
    assert advance(project)["phase"] == "blocked"
    assert not log["runs"] and len(log["calls"]) == 1
    assert project.panel._read("lab/split-1") is None
    del log["analysis"]
    command(project, "redesign", reason="add sensitivity")
    assert advance(project)["phase"] == "protocol"
    assert log["calls"][-1]["plan"]["analysis"]["sensitivity"]["resamples"] == 1500


def test_only_the_preapproved_rule_can_resolve_conflicting_tests(lab):
    project, log = lab
    log.update(expected="inconclusive", analysis=dict(test="paired_bootstrap", unit="one seed",
               rationale="mean", alpha=0.1, resamples=1400, seed=17, rule="require_agreement",
               sensitivity=dict(test="paired_t", alpha=0.05)))
    assert advance(project)["phase"] == "protocol"
    command(project, "pilot")
    pilot = advance(project)["attempts"][-1]["summary"]
    assert pilot["agreement"] is None and pilot["sensitivity"]["verdict"] == "pilot"
    command(project, "seal", reason="ignore the second check")
    project = resume(project)
    result = advance(project)["result"]
    assert len(log["runs"]) == 2
    assert result["primary"]["verdict"] == "supported"
    assert result["sensitivity"]["reason"] == "zero_variance"
    assert result["verdict"] == "inconclusive" and result["agreement"] is False
    assert log["calls"][-1]["measurements"] == result
    assert project.panel._read("lab/report")["summary"] == result


def test_sensitivity_changes_after_approval_block_dispatch(lab):
    project, log = lab
    advance(project)
    command(project, "pilot")
    advance(project)
    command(project, "seal")
    state = project.store.snapshot()["lab"]
    state["plan"]["analysis"]["sensitivity"]["seed"] += 1
    project.store.publish("changed", "changed", patch={"lab": state})
    with pytest.raises(ValueError, match="registered artifacts"):
        project.advance()
    assert len(log["runs"]) == 1 and project.panel._read("lab/final-started") is None


@pytest.mark.parametrize("calls", [True, 5, 17, "9", 8.5])
def test_experiment_budget_bounds(tmp_path, calls):
    with pytest.raises(SetupError):
        _brief(tmp_path / "brief", dict(topic="study", discovery=True, agent_calls=calls))
