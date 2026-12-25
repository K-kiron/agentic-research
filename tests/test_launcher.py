"""Graphical entry, setup isolation, shared charges and PI gates."""

from contextlib import closing
from http.client import HTTPConnection
import io
import json
from threading import Thread
from urllib.parse import urlsplit

import pytest

from agentic_research import retrieval
from agentic_research.budget import Budget
from agentic_research.launcher import Library, _in_flight
from agentic_research.native_models import NativeDriver
from agentic_research.workspace_server import serve_launcher


KEY = "local-test-secret-only"
PROFILE = dict(provider="openai", id="p", model="test-reader", base_url="", key=KEY,
               input_per_million=1, output_per_million=2, max_output_tokens=8192)
SOURCE = dict(title="Test methods", url="https://example.org/", text="A small local methods note.")
CONFIG = dict(profiles=[PROFILE], topic="Test research", source=SOURCE, cap="5", holdback="1")


def send(app, action, **options):
    return app.command(dict(revision=app.revision, action=action, **options))


def get(url, endpoint, body=None, headers=None):
    address = urlsplit(url)
    with closing(HTTPConnection(address.hostname, address.port, timeout=5)) as client:
        client.request("GET" if body is None else "POST", address.path + endpoint, body, headers or {})
        with client.getresponse() as response:
            assert response.getheader("Cache-Control") == "no-store"
            return response.status, response.read()


def test_session_separates_setup_from_project_and_keeps_secrets_private(tmp_path):
    with Library(tmp_path) as app, serve_launcher(app) as srv:
        worker = Thread(target=srv.serve_forever, args=(0.01,))
        worker.start()
        try:
            for route in ("", "launcher.js", "launcher.css", "art/station.png"):
                assert get(srv.url, route)[0] == 200
            for private in ("api/snapshot", "api/events", "draft.json", "profiles.json"):
                assert get(srv.url, private)[0] == 404
            data = json.loads(get(srv.url, "api/setup")[1])
            post = dict(action="create", revision=data["revision"], **CONFIG)
            headers = {"Origin": srv.origin, "X-CSRF-Token": data["csrf"], "Content-Type": "application/json"}
            for edits in ({"Origin": "null"}, {"Host": "bad"}, {"X-CSRF-Token": "fake"}):
                assert get(srv.url, "api/setup", json.dumps(post), headers | edits)[0] == 403
            assert get(srv.url, "api/commands", json.dumps(post), headers)[0] == 404
            assert get(srv.url, "api/setup", b"{" * 65537, headers)[0] == 400
            status, result = get(srv.url, "api/setup", json.dumps(post), headers)
            assert status == 200
            assert get(srv.url, "api/setup", json.dumps(post), headers)[0] == 409
            url = json.loads(result)["url"]
            assert get(url, "api/setup")[0] == 404
            assert get(url, "", headers={"Sec-Fetch-Site": "same-site"})[0] == 200
            assert get(url, "api/snapshot", headers={"Sec-Fetch-Site": "same-site"})[0] == 403
            state = json.loads(get(url, "api/snapshot")[1])
            assert state["work"] == "team" and len(state["team"]["members"]) == 12
            assert state["budget"]["requests"] == 0 and not state["demo"]
            assert KEY not in str(state) and KEY not in str(app.snapshot())
            state["team"]["members"][0]["strategy"] = KEY
            leaked = dict(id="bad", action="save_team", team=state["team"], team_version=1,
                          decision_id=state["decision"]["id"])
            auth = {"Origin": url.split("/", 3)[0]+"//"+urlsplit(url).netloc, "X-CSRF-Token": state["csrf"],
                    "Content-Type": "application/json"}
            assert get(url, "api/commands", json.dumps(leaked), auth)[0] == 409
        finally:
            srv.shutdown()
            worker.join()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes()


def test_test_and_team_share_budget_and_routes_are_frozen(tmp_path, monkeypatch):
    calls = []

    def call(self, system, payload):
        calls.append(payload)
        self.usage.update(requests=1, reported_requests=1, prompt_tokens=14, completion_tokens=5)
        return {"ok": True}

    monkeypatch.setattr("agentic_research.model_router.find_spec", lambda _: True)
    monkeypatch.setattr(NativeDriver, "complete_json", call)
    with Library(tmp_path) as app:
        request = dict(action="test", revision=0, profile=PROFILE, cap=4, holdback=1)
        assert app.command(request)["cost"] == 24
        assert "error" in app.command(request)
        assert len(calls) == 1
        assert "error" in send(app, "create", **dict(CONFIG, cap="1.000024"))
    with Library(tmp_path) as app:
        assert app.snapshot()["budget"]["spent"] == 24
        result = send(app, "create", **CONFIG)
        assert result["url"].endswith("#team") and not result["budget"]
        entry, = app.snapshot()["projects"]
        assert entry["active"] and entry["profiles"][0].get("key") is None
        project, _ = app.sessions[entry["id"]]
        totals = project.budget.summary()
        assert totals["cap"] == 5000000 and totals["spent"] == 24 and totals["available"] == 3999976
        with pytest.raises(ValueError):
            project.budget.set_draft_limits(9000000, 0)
    with Library(tmp_path) as app:
        entry, = app.snapshot()["projects"]
        assert not entry["active"]
        for edits in (dict(key=""), dict(model="other"), dict(input_per_million=0)):
            assert "error" in send(app, "resume", id=entry["id"], profiles=[PROFILE | edits])
        updated = [dict(PROFILE, key="new-test-string")]
        assert "url" in send(app, "resume", id=entry["id"], profiles=updated)
        assert len(calls) == 1
        project, _ = app.sessions[entry["id"]]
        assert project.budget.summary() == totals
        project.store.publish("stop", "Stopped", patch=dict(status="stopped", work="done", decision=None))
    with Library(tmp_path) as app:
        assert "url" in send(app, "resume", id=entry["id"], profiles=[])
        assert app.snapshot()["projects"][0]["archived"]


def test_retrieval_defaults_to_topic_and_failure_preserves_draft(tmp_path, monkeypatch):
    calls = []

    def fetch(request, **kwargs):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise OSError("private upstream detail")
        return io.BytesIO(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
                          b'<id>https://arxiv.org/abs/2201.11111</id><title>Note</title>'
                          b'<published>2022-01-30</published><updated>2022-02-01</updated>'
                          b'<author><name>Author</name></author><summary>Abstract.</summary></entry></feed>')

    monkeypatch.setattr(retrieval, "urlopen", fetch)
    with Library(tmp_path) as app:
        for edits in (dict(topic=""), dict(query=KEY), dict(source=dict(SOURCE, url="file:///test"))):
            assert "error" in send(app, "create", **(CONFIG | edits))
        assert not calls
        request = dict(CONFIG, source=None, query="", limit=3)
        reply = send(app, "create", **request)
        assert "error" in reply and "private upstream" not in str(reply)
        draft = app.draft.project_id
        assert "url" in send(app, "create", **request)
        assert "search_query=Test+research" in calls[0] and "max_results=3" in calls[0]
        project, _ = next(iter(app.sessions.values()))
        assert project.budget.project_id == draft
        assert project.config["retrieval"]["query"] == request["topic"]
        assert "Abstract." in project.store.snapshot()["sources"][0]["excerpt"]


def test_separate_execution_grant_rejects_stale_and_duplicate_decisions(tmp_path):
    with Library(tmp_path) as app:
        assert "url" in send(app, "create", **CONFIG)
        pid, = app.sessions
        project, _ = app.sessions[pid]
        assert "error" in send(app, "resume", id=pid, allow_execution=True, execution_id="wrong")
        assert not project.allow_execution
        gate = dict(kind="execution", id="gate", design_digest="approved-version", actions=[dict(id="stop")])
        project.store.publish("planned", "Check", patch=dict(decision=gate))
        info, = app.snapshot()["projects"]
        assert info["execution"]
        args = dict(id=pid, allow_execution=True, execution_id=info["execution_id"])
        assert send(app, "resume", **args)["url"].endswith("#pi")
        assert "error" in send(app, "resume", **args)
        assert project.allow_execution
        state = project.store.snapshot()
        assert state["status"] == "waiting" and state["decision"]["id"] != "gate"
        assert state["decision"]["actions"][0]["id"] == "execute"
        assert not _in_flight(state)
        assert _in_flight(dict(state, decision={"kind":"budget"}))
        assert _in_flight(dict(state, status="running"))


def test_interrupted_draft_and_demo_are_separate(tmp_path):
    with Library(tmp_path) as app:
        ledger = app._budget(CONFIG)
        ledger.reserve("probe", "connection", 500)
        assert "url" in send(app, "demo")
        assert app.snapshot()["projects"][0]["demo"]
    with Library(tmp_path) as app:
        assert app.snapshot()["budget"]["unknown"] == 500
        assert "error" in send(app, "create", **CONFIG)
        assert send(app, "reset")["budget"] is None
        assert Budget.open(ledger.path.parent).summary()["unknown"] == 500
        assert "error" in send(app, "resume", id="../")
        assert "url" in send(app, "create", **CONFIG)
    (tmp_path/"draft.json").write_text("?", encoding="utf-8")
    with Library(tmp_path) as app:
        assert app.snapshot()["damaged"]
        assert "error" in send(app, "create", **CONFIG)
        assert not send(app, "reset")["damaged"]
