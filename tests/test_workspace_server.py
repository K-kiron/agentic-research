"""The local PI interface exposes only explicit views of committed state."""

from contextlib import closing
from http.client import HTTPConnection
import json
from threading import Thread

import pytest

from agentic_research.workspace_server import serve
from agentic_research.workspace_store import ProjectStore


@pytest.fixture
def server(tmp_path):
    project = tmp_path / "project"
    store = ProjectStore(project)
    store.publish("proposal", "请选择", patch={"decision": {"id": "v1"}})
    (project / "study-report.html").write_text("<h1>Report</h1>", encoding="utf-8")
    (tmp_path / "private.txt").write_text("private", encoding="utf-8")

    def apply(snapshot, command):
        if command["action"] != "accept":
            raise ValueError("Invalid choice")
        return "accepted", "Accepted", {"decision": None}

    with serve(store, port=0, apply=apply, enrich=lambda s: dict(s, budget=1),
               reports=lambda: {"report": project / "study-report.html",
                                "experiments/exp-1/report.html": project / "study-report.html",
                                "private": tmp_path / "private.txt"}) as srv:
        worker = Thread(target=srv.serve_forever, args=(0.02,))
        worker.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            worker.join()


def request(server, route, method="GET", body=None, headers=None):
    with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
        client.request(method, route if route.startswith("/") else server.base + route, body, headers or {})
        with client.getresponse() as response:
            assert response.getheader("Cache-Control") == "no-store"
            assert response.getheader("X-Content-Type-Options") == "nosniff"
            return response.status, response.read()


def test_workspace_routes_are_scoped_to_session_and_do_not_expose_project_files(server):
    assert server.url == f"http://127.0.0.1:{server.server_port}{server.base}"
    assert "寻证号".encode() in request(server, "")[1]
    for route in ("workspace.js", "workspace.css", "team.js", "team.css", "scene.js", "style.css", "art/station.png"):
        assert request(server, route)[0] == 200
    assert request(server, "reports/report") == (200, b"<h1>Report</h1>")
    assert request(server, "reports/experiments/exp-1/report.html") == (200, b"<h1>Report</h1>")
    for route in ("reports/private", "reports/../private.txt", "project.sqlite3", "study-report.html",
                  "art/../workspace.js", "api/../reports/report"):
        assert request(server, route)[0] == 404
    assert request(server, "/api/snapshot")[0] == 403
    for headers in ({"Host": "example.org"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
        assert request(server, "api/snapshot", headers=headers)[0] == 403


def test_served_study_report_preserves_only_available_links(server):
    root = server.store.root
    report = root / "study-report.html"
    registry = root / "evidence.json"
    registry.write_text("{}", encoding="utf-8")
    (root / "state.json").write_text("{}", encoding="utf-8")
    original = (
        '<article id="rq-A"><a href="#rq-A">A</a> <a href="evidence.json">Measurements</a>'
        ' <a href="state.json">Study state</a> <a href="phases/design/request.json">Request</a>'
        ' <a href="experiments/child/run/report.html">Child experiment report</a>'
        ' <a href="https://example.org">Source URL</a> <a href="#missing">Missing</a>'
        ' <a href="missing.txt">Unavailable</a> <a href="private.txt">Private</a></article>'
    )
    report.write_text(original, encoding="utf-8")
    server.reports = lambda: {"study-report.html": report, "evidence.json": registry,
                              "private.txt": root.parent / "private.txt", "missing.txt": root / "missing.txt"}
    assert request(server, "reports/study-report.html") == (200, (
        b'<article id="rq-A"><a href="#rq-A">A</a> <a href="evidence.json">Measurements</a>'
        b' Study state Request Child experiment report Source URL Missing Unavailable Private</article>'
    ))
    assert request(server, "reports/evidence.json") == (200, b"{}")
    assert request(server, "reports/state.json")[0] == 404
    assert report.read_text(encoding="utf-8") == original


def test_csrf_origin_json_limits_and_decision_scope(server):
    status, payload = request(server, "api/snapshot")
    snapshot = json.loads(payload)
    assert status == 200 and snapshot["seq"] == 1 and snapshot["budget"] == 1
    headers = {"Content-Type": "application/json", "Origin": server.origin, "X-CSRF-Token": snapshot["csrf"]}
    command = {"id": "1", "action": "accept", "decision_id": "v1"}
    body = json.dumps(command)
    for k in ("Origin", "X-CSRF-Token"):
        missing = headers.copy()
        del missing[k]
        assert request(server, "api/commands", "POST", body, missing)[0] == 403
    for changes in ({"Origin": "https://example.org"}, {"Host": "example.org"}, {"X-CSRF-Token": "old"}):
        assert request(server, "api/commands", "POST", body, headers | changes)[0] == 403
    assert request(server, "api/commands", "POST", body, headers | {"Content-Type": "text/plain"})[0] == 400
    for malformed in (b'{"id":"a","id":"b"}', b'{"cost":NaN}', b"{" * 65537, b"\xff"):
        assert request(server, "api/commands", "POST", malformed, headers)[0] == 400
    assert server.store.snapshot()["seq"] == 1
    reply = request(server, "api/commands", "POST", body, headers)
    assert reply[0] == 200 and json.loads(reply[1]) == {"ok": True, "seq": 2}
    assert request(server, "api/commands", "POST", body, headers) == reply
    stale = json.dumps(dict(command, id="2"))
    assert request(server, "api/commands", "POST", stale, headers)[0] == 409
    assert server.store.snapshot()["seq"] == 2


def test_stream_reconnect_uses_last_committed_id_and_observes_future_events(server):
    server.store.publish("next", "阅读")
    for route, headers, status in [
        ("api/events?after=-1", {}, 400),
        ("api/events?after=1", {"Last-Event-ID": "bad"}, 400),
        ("api/events?after=3", {}, 409),
    ]:
        assert request(server, route, headers=headers)[0] == status
    with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
        client.request("GET", server.base + "api/events?after=0", headers={"Last-Event-ID": "1"})
        with client.getresponse() as response:
            assert response.status == 200 and response.getheader("Content-Type").startswith("text/event-stream")
            for seq in (2, 3):
                if seq == 3:
                    server.store.publish("later", "Done")
                assert response.readline() == b"id: %d\n" % seq
                assert json.loads(response.readline().removeprefix(b"data: ")) == server.store.events(seq-1)[0]
                assert response.readline() == b"\n"
