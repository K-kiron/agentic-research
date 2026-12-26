"""Archived statistics are a fixed, local read of the original evidence."""

from hashlib import sha256
import json
from threading import Thread

import pytest
from test_isolated_lab import advance, command, lab  # noqa: F401
from test_workspace_server import request

from agentic_research import analysis_review, experiment_contract as contract, isolated_lab, isolated_runner
from agentic_research.workspace_server import serve


def archive(project):
    assert advance(project)["phase"] == "protocol"
    command(project, "pilot")
    assert advance(project)["phase"] == "lock"
    command(project, "seal")
    assert advance(project)["phase"] == "done"
    command(project, "finish")
    advance(project)


@pytest.mark.parametrize("historical", [True, False])
def test_server_receipt_never_dispatches_or_changes_results(lab, monkeypatch, historical):  # noqa: F811
    project, log = lab
    if historical:
        # Reproduce the original three-field registration and fixed host bootstrap.
        monkeypatch.setattr(isolated_lab.Session, "_plan", staticmethod(contract.design))
        log["analysis"] = dict(test="paired_bootstrap", unit="one seed", rationale="estimate the mean")
        log["parameters"] = dict(alpha=0.05, bootstrap_resamples=10000, rate=2)
    archive(project)
    state = project.store.snapshot()
    original = state["lab"]["final_run"]
    calls = len(log["calls"])
    monkeypatch.setattr(isolated_runner, "run_program", lambda *_: pytest.fail("holdout executed"))
    with serve(project.store, port=0, apply=None, enrich=None, reports=None) as srv:
        worker = Thread(target=srv.serve_forever, args=(0.02,))
        worker.start()
        try:
            route = "api/analysis-review"
            assert request(srv, route, headers={"Origin": "https://example.org"})[0] == 403
            assert request(srv, route + "?resamples=1200")[0] == 404
            status, data = request(srv, route)
            assert status == 200 and request(srv, route) == (status, data)
            receipt = json.loads(data)
            assert receipt["protocol_sha256"] == state["history"][-2]["protocol"]
            assert receipt["observations_sha256"] == sha256(original["stdout"].encode()).hexdigest()
            assert not {"inputs", "code", "stdout", "records"}.intersection(receipt)
            result = receipt["summary"]
            if historical:
                assert receipt["mode"] == "retrospective"
                assert result["primary"]["resamples"] == 2000
                assert result["sensitivity"]["resamples"] == 10000
                assert result["primary"]["ci"] == original["summary"]["ci"]
                assert "sensitivity" not in original["summary"]
            else:
                assert receipt["mode"] == "registered"
                assert result == original["summary"]
            assert project.store.snapshot() == state and project.study.audit()["ok"]
            assert len(log["runs"]) == 2 and len(log["calls"]) == calls
            project.reports()["review/lab/final.json"].write_text("private")
            status, data = request(srv, route)
            assert status == 409 and b"private" not in data
        finally:
            srv.shutdown()
            worker.join()


@pytest.mark.parametrize("params", [
    {}, {"bootstrap_resamples": 2000}, {"bootstrap_resamples": True}, {"bootstrap_resamples": 50001},
    {"bootstrap_resamples": 10000, "alpha": 0.1}, {"bootstrap_resamples": 10000, "bootstrap_seed": 16},
])
def test_legacy_settings_are_never_inferred_from_ambiguous_fields(params):
    plan = dict(analysis={"test": "paired_bootstrap"}, parameters=params)
    assert analysis_review._historical_check(plan, {}) is None
