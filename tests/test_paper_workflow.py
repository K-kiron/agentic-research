"""Exercise the real paper state machine, ledger and loopback API without any provider."""

from io import BytesIO
import json
from threading import Event, Thread
import time
from zipfile import ZipFile

import pytest
from test_analysis_review import archive
from test_isolated_lab import lab  # noqa: F401
from test_workspace_server import request

from agentic_research import isolated_runner
from agentic_research.core import _atomic, _load
from agentic_research.llm import ChatDriver
from agentic_research.paper_evidence import SECTIONS
from agentic_research.paper_workflow import PaperDesk, PaperError
from agentic_research.workspace_server import serve


def answer(data):
    if "focus" in data:
        return dict(recommendation="revise", section="methods", comment="Check the unit.",
                    request="Clarify the unit.")
    text = ["Queue delays.", "Paired queue delays.", "Paired queue delays by seed."][data["paper_version"] - 1]
    draft = dict(title="Queue delays", sections={k: [dict(text=text, refs=["S1", "P", "R"])] for k in SECTIONS},
                 quotes={"S1": "queue"})
    if "previous" in data:
        return dict(draft=draft, responses=[dict(id=r["id"], response="Updated the unit.")
                                           for r in data["reviews"]])
    return draft


@pytest.fixture
def desk(lab, monkeypatch):  # noqa: F811
    project, log = lab
    archive(project)
    monkeypatch.setattr(isolated_runner, "run_program", lambda *_: pytest.fail("unexpected dispatch"))
    log.update(requests=[], respond=answer)

    def send(driver, system, request):
        driver.usage.update(requests=1, prompt_tokens=100, completion_tokens=20, reported_requests=1)
        log["requests"].append(request)
        return log["respond"](request["payload"])

    monkeypatch.setattr(ChatDriver, "complete_json", send)
    return PaperDesk(project, archived=True), log


def command(view, action="start", reason="", **kwargs):
    return dict(version=view["version"], evidence_sha256=view["evidence_sha256"],
                action=action, reason=reason, **kwargs)


def done(session):
    deadline = time.monotonic() + 60
    while session.active and time.monotonic() < deadline:
        time.sleep(.02)
    assert not session.active
    return session.snapshot()


def test_paper_api_and_ledger(desk):
    session, log = desk
    project = session.project
    before = project.store.snapshot()
    charges = project.budget.summary()["requests"]
    with serve(project.store, port=0, apply=None, enrich=project.enrich, reports=None, paper=session) as srv:
        worker = Thread(target=srv.serve_forever, args=(.02,))
        worker.start()
        try:
            assert json.loads(request(srv, "api/snapshot")[1])["paper_available"]
            start = json.loads(request(srv, "api/paper")[1])
            assert start["keys"][0]["required"] is False and not session.path.exists()
            assert request(srv, "paper/paper.md")[0] == 409
            headers = {"Origin": srv.origin, "X-CSRF-Token": srv.csrf, "Content-Type": "application/json"}

            def send(*args):
                return request(srv, "api/paper", "POST", json.dumps(command(*args)), headers)[0]

            assert request(srv, "api/paper", "POST", "{}")[0] == 403
            assert send(dict(start, evidence_sha256="stale")) == 409
            assert send(start) == 200 and send(start) == 409
            decision = done(session)
            assert decision["phase"] == "decision", decision["events"]
            assert decision["calls"] == 8 and len(log["requests"]) == 8
            assert len(decision["drafts"][1]["responses"]) == 3
            for offset in (0, 4):
                reviewers = [x["payload"] for x in log["requests"][offset+1:offset+4]]
                assert len({r["focus"] for r in reviewers}) == 3
                assert all("reviews" not in r and "previous" not in r and "research_strategy" in r
                           for r in reviewers)
                assert all(r["draft"] == reviewers[0]["draft"] for r in reviewers)
            assert b"<svg" in request(srv, "paper/v2.html")[1]
            assert request(srv, "paper/../paper.json")[0] == 404
            assert request(srv, "paper/manuscript.zip")[0] == 409
            assert send(decision, "approve") == send(decision, "revise") == 409
            assert send(decision, "revise", "Clarify the unit.") == 200
            final = done(session)
            assert final["actions"] == ["approve", "explore", "investigate", "audit", "stop"]
            assert send(final, "approve", "All requested units clarified.") == 200
            status, data = request(srv, "paper/manuscript.zip")
            assert status == 200
            with ZipFile(BytesIO(data)) as bundle:
                assert set(bundle.namelist()) == {"paper.html", "paper.md", "history.json",
                                                  "pairs.svg", "intervals.svg"}
                assert bundle.read("paper.html") == request(srv, "paper/v3.html")[1]
                history = json.loads(bundle.read("history.json"))
                assert history["session"]["phase"] == "approved"
                assert history["session"]["calls"] == 12
                assert "Paired queue delays by seed" in bundle.read("paper.md").decode()
            assert request(srv, "paper/paper.md")[0] == 200
            assert project.store.snapshot() == before and len(log["runs"]) == 2
            assert project.budget.summary()["requests"] == charges + 12
            assert project.study.audit()["ok"]
            project.reports()["review/lab/final.json"].write_text("changed")
            assert request(srv, "paper/paper.md")[0] == 409
        finally:
            srv.shutdown()
            worker.join()


def test_malformed_then_explicit_resume_and_reject(desk):
    session, log = desk
    key = "sensitive-value"
    with pytest.raises(PaperError):
        session.command(command(session.snapshot(), reason=key, keys={"main": key}))
    log["respond"] = lambda _: {}
    session.command(command(session.snapshot(), keys={"main": key}))
    blocked = done(session)
    assert blocked["phase"] == "blocked" and blocked["calls"] == 2
    assert "correction" in log["requests"][1]["payload"] and not blocked["drafts"]
    assert key not in session.path.read_text(encoding="utf-8")
    assert key not in json.dumps(log["requests"])
    log["respond"] = lambda p: dict(answer(p), recommendation="reject") if "focus" in p else answer(p)
    restored = PaperDesk(session.project, archived=True)
    assert restored.snapshot()["phase"] == "blocked"
    restored.command(command(blocked, "resume"))
    view = done(restored)
    assert view["actions"] == ["revise", "explore", "investigate", "audit", "stop"]
    with pytest.raises(PaperError):
        restored.command(command(view, "approve", "Override"))
    record = _load(restored.path)
    record["data"]["phase"] = "approved"
    _atomic(restored.path, record)
    with pytest.raises(PaperError):
        restored.file("paper.html")


def test_pending_charge_blocks_before_dispatch(desk):
    session, log = desk
    budget = session.project.budget
    budget.reserve("lost-receipt", "judge", 10)
    budget.settle("lost-receipt", None)
    session.command(command(session.snapshot()))
    view = done(session)
    assert view["phase"] == "blocked" and "预算" in view["message"]
    assert log["requests"] == [] and budget.summary()["unknown"] == 10


@pytest.mark.parametrize("stop", [True, False])
def test_stop_or_interruption_discards_late_response(desk, stop):
    session, log = desk
    entered, release = Event(), Event()

    def pause(data):
        entered.set()
        assert release.wait(10)
        return answer(data)

    log["respond"] = pause
    session.command(command(session.snapshot()))
    try:
        assert entered.wait(5)
        if stop:
            session.command(command(session.snapshot(), "stop"))
        else:
            session.close()
    finally:
        release.set()
    restored = PaperDesk(session.project, archived=True)
    view = restored.snapshot()
    assert view["phase"] == ("stopped" if stop else "blocked")
    assert view["calls"] == 1 and view["drafts"] == []
    assert len(log["requests"]) == 1
