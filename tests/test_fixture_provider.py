"""Exercise the launcher fixture through the actual compatible model transport."""

from http.server import ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import pytest

from agentic_research.llm import ChatDriver
from agentic_research.taste import taste_inputs
from agentic_research.workspace import Project
from agentic_research.workspace_decisions import transition
from tools.xunzheng.fixture_provider import Handler, MODELS


@pytest.fixture
def endpoint():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()


def test_fixture_reports_both_probe_outcomes_and_refuses_credentials(endpoint, monkeypatch):
    for model in [*MODELS, "fixture-fail"]:
        driver = ChatDriver(base_url=endpoint, model=model)
        assert driver.complete_json("Test", {"role": "connection"}) == {"ok": model in MODELS}
        assert driver.usage["reported_requests"] == 1
    monkeypatch.setenv("FIXTURE_DUMMY_KEY", "unused")
    with pytest.raises(RuntimeError, match="403"):
        ChatDriver(base_url=endpoint, model="fixture-reader", api_key_env="FIXTURE_DUMMY_KEY").complete_json(
            "Test", {"role": "connection"})


def test_fixture_reaches_design_with_indexed_sources_and_cross_model_ballots(endpoint, tmp_path):
    profiles = {name: dict(provider="compatible", model=name, base_url=endpoint,
                           max_output_tokens=8192, input_per_million=1, output_per_million=2)
                for name in MODELS}
    models = dict(default="fixture-research", profiles=profiles, judges=list(profiles))
    project = Project(tmp_path, brief=taste_inputs()[0], team=True, cap=5_000_000, models=models)

    def send(action, **kwargs):
        snapshot = project.store.snapshot()
        project.store.command(dict(id=uuid4().hex, decision_id=snapshot["decision"]["id"],
                                   team_version=1, action=action, **kwargs), transition)

    send("launch", team=project.store.snapshot()["team"])
    project.advance()
    project.advance()
    review = project.store.snapshot()
    assert len(review["ballots"]) == len(review["cards"]) == 3
    assert project.budget.summary()["spent"] == 9 * 2000
    send("select", choice="RQ3")
    project.advance()
    state = project.store.snapshot()
    assert state["decision"]["kind"] == "execution"
    assert "informative" in state["plan"]
    assert project.study.audit()["ok"]
