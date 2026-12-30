"""Offline model traffic and source fixtures for autonomous literature work."""

from http.client import HTTPConnection
import json
from threading import Thread

import pytest

from agentic_research import paper_sources
from agentic_research.agenda import FIELDS
from agentic_research.core import _load
from agentic_research.launcher import _brief
from agentic_research.llm import ChatDriver
from agentic_research.study_report import render_study_report
from agentic_research.workspace import Project
from agentic_research.workspace_decisions import transition
from agentic_research.workspace_server import serve


FIRST, SECOND, REF = "2401.00001", "2402.12345", "2310.10000"
TOPIC = "How well does the proposed control work?"
SPEC = dict(provider="compatible", model="reader", base_url="http://localhost:1234/v1",
            input_per_million=1, output_per_million=1, max_output_tokens=2000)
ROUTES = dict(default="main", profiles=dict(main=SPEC, alternate=dict(SPEC, model="critic")))


def test_cli_topic_discovery_waits_for_team_launch_and_resumes(tmp_path, monkeypatch):
    from agentic_research.cli import main
    from agentic_research.workspace_server import _Server

    root = tmp_path / "workspace"
    routes = tmp_path / "models.json"
    routes.write_text(json.dumps(ROUTES), encoding="utf-8")
    args = ["workspace", "--directory", str(root), "--models", str(routes)]
    observed = []

    def inspect(server):
        project = server.paper.project
        observed.append(project.store.snapshot())
        assert project.study.status()["budget"]["agent_calls"] == 9
        assert project.budget.summary()["requests"] == 0
        assert not project.allow_execution

    monkeypatch.setattr(_Server, "serve_forever", inspect)
    monkeypatch.setattr(Project, "run", lambda self: self.advance())
    monkeypatch.setattr(paper_sources, "search", lambda *_: pytest.fail("premature search"))
    assert main([*args, "--topic", TOPIC, "--discover", "--agent-calls", "9", "--max-usd", "2"]) == 0
    assert main([*args, "--resume"]) == 0
    first, resumed = observed
    assert first == resumed and first["topic"] == TOPIC and not first["sources"]
    assert first["decision"]["kind"] == "team" and first["discovery"]["phase"] == "pending"


@pytest.mark.parametrize("args", [
    ["--topic", TOPIC, "--discover", "--arxiv-query", "control"],
    ["--topic", TOPIC, "--discover", "--limit", "2"],
    ["--demo", "--discover"],
    ["--topic", TOPIC, "--agent-calls", "7", "--arxiv-query", "control"],
])
def test_cli_rejects_conflicting_discovery_options(tmp_path, args):
    from agentic_research.cli import main

    root = tmp_path / "workspace"
    assert main(["workspace", "--directory", str(root), *args]) == 1
    assert not root.exists()


def paper(pid):
    return dict(id=pid, title=f"Paper {pid}", url="https://arxiv.org/abs/" + pid, abstract="Abstract only.")


def corpus(item):
    pid = item["id"]
    return dict(text=f"Result for {pid}.\n" + "Method details. " * 1600 + "\nA missing control.",
                format="html", url=f"https://arxiv.org/html/{pid}v2",
                complete=pid != REF, references=[REF] if pid == FIRST else [])


def respond(request):
    data = request["payload"]
    match data.get("discovery_task", request["role"]):
        case "plan":
            return dict(strategy="Seek contrary evidence", queries=[f"controls {data['round']}"])
        case "select":
            return dict(ids=[FIRST if data["round"] == 1 else REF], reason="Check original")
        case "read":
            return dict(notes=[dict(span="s1", finding="Measurement", limitation="Small sample")])
        case "assess":
            ids = [p["id"] for p in data["evidence"]]
            return dict(ready=True, question="Is this robust vs baseline?", gap="Check ablation",
                        evidence=ids, reason="Two measurements needed.")
        case "literature":
            return dict(works=[dict(source_id="p1", role="recent", method="M", findings="F",
                                    limitations="L", quote="@1.1")], coverage="sufficient",
                        coverage_limits=["Only two papers."], search_queries=["Future work"])
        case "agenda":
            card = {k: "Example" for k in FIELDS if k != "source_ids"}
            quote = next(iter(data["sources"][data["primary_source"]]["text"]))
            return dict(cards=[dict(card, quote=quote, question=data["research_strategy"]["focus"])])
        case "judge":
            labels = list(data["cards"])
            return dict(ranking=labels, fund=labels[:1], objection="Weak evidence", test="Controls",
                        scores={k: dict(novelty=2, rigor=3, feasibility=4) for k in labels})
    raise AssertionError("Unexpected dispatch")


@pytest.fixture
def network(monkeypatch):
    log = dict(search=[], follow=[], calls=[], read=[])

    def search(query, limit):
        log["search"].append(query)
        return [paper(FIRST)] if query.endswith("1") else [paper(FIRST), paper(SECOND)]

    def resolve(ids):
        log["follow"].append(ids)
        return [paper(REF)]

    def read(item):
        log["read"].append(item["id"])
        return corpus(item)

    def complete(driver, system, request):
        driver.usage.update(requests=1, prompt_tokens=100, completion_tokens=20, reported_requests=1)
        log["calls"].append((driver.model, request))
        return respond(request)

    monkeypatch.setattr(paper_sources, "search", search)
    monkeypatch.setattr(paper_sources, "resolve", resolve)
    monkeypatch.setattr(paper_sources, "read", read)
    monkeypatch.setattr(ChatDriver, "complete_json", complete)
    return log


def action(project, name, **kwargs):
    state = project.store.snapshot()
    project.store.command(dict(action=name, decision_id=state["decision"]["id"], id=name, **kwargs), transition)


def start(tmp_path, *, launch=True):
    brief = _brief(tmp_path / "inputs", dict(topic=TOPIC, discovery=True))
    project = Project(tmp_path / "live", brief=brief, discovery=True, team=True, models=ROUTES,
                      credentials={"main": "", "alternate": ""}, cap=2_000_000)
    if launch:
        team = project.store.snapshot()["team"]
        team["members"][1]["profile"] = "alternate"
        action(project, "launch", team=team, team_version=1)
    return project


def resume(project):
    return Project(project.root, models=ROUTES, credentials={"main": "", "alternate": ""})


def test_topic_only_search_through_blind_review_and_source_integrity(network, tmp_path):
    project = start(tmp_path, launch=False)
    state = project.store.snapshot()
    assert not state["sources"] and not any(network.values())
    assert state["discovery"]["phase"] == "pending"
    state["team"]["members"][1]["profile"] = "alternate"
    action(project, "launch", team=state["team"], team_version=1)
    project.advance()
    state = project.store.snapshot()
    view = state["discovery"]
    assert view["phase"] == "ready" and view["round"] == 2
    assert network["search"] == ["controls 1", "controls 2"] and network["follow"] == [[REF]]
    assert network["read"] == [FIRST, REF]
    assert len(view["papers"]) == 3
    first, unread, cited = view["papers"]
    assert unread["status"] == "found" and "source_id" not in unread
    assert first["status"] == "read" and cited["status"] == "partial" and cited["via"] == FIRST
    for p in [first, cited]:
        assert p["processed"] == p["chunks"] == len(p["notes"]) == 2
        original = _load(project.study.directory / p["artifact"])["result"]["text"]
        for note in p["notes"]:
            assert original.startswith(note["quote"], note["offset"])
    events = [e["kind"] for e in state["events"]]
    assert events.index("discovery.searching") < events.index("discovery.reading") < events.index("discovery.ready")
    calls = network["calls"]
    assert all("research_strategy" in req["payload"] for _, req in calls)
    plans = [(route, req["payload"]) for route, req in calls if req["payload"]["discovery_task"] == "plan"]
    assert plans[1][0] == "critic" and plans[1][1]["previous"][0]["gap"] == "Check ablation"
    assert plans[1][1]["evidence"][0]["notes"][0]["finding"] == "Measurement"
    project = resume(project)
    project.advance()
    project.advance()
    state = project.store.snapshot()
    assert state["decision"]["kind"] == "review" and len(state["cards"]) == 4 and len(state["ballots"]) == 3
    assert project.budget.summary()["spent"] == len(calls) * 120
    assert project.study.audit()["ok"]
    assert not _load(project.study.directory / "brief.json")["sources"]
    assert len(project.study.read_brief(project.study.status())["sources"]) == 2
    authors = [req["payload"] for _, req in calls if req["role"] == "agenda"]
    assert authors[0]["discovery"]["question"] == view["question"]
    assert all("question" not in a["discovery"] for a in authors[1:])
    assert [a["primary_source"] for a in authors] == ["p1", "p2", "p1", "p2"]
    for card, author in zip(state["cards"], authors, strict=True):
        assert card["source_ids"] == [author["primary_source"]]
        assert card["quote"] in project.study._sources()[author["primary_source"]]["text"]
    assert "Measurement" not in state["sources"][0]["excerpt"]
    report = render_study_report(project.study).read_text(encoding="utf-8")
    assert 'href="review/discovery/brief.json"' in report and "Initial topic" in report
    (project.study.directory / first["artifact"]).write_text("changed")
    with pytest.raises(ValueError, match="evidence changed"):
        resume(project)


@pytest.mark.parametrize("extra", [{"role": "literature"}, {"role": "judge"},
                                  {"role": "literature", "extra": True}])
def test_cross_reading_preserves_the_response_and_only_removes_an_echoed_role(
        network, tmp_path, monkeypatch, extra):
    project = start(tmp_path)
    project.advance()
    original = respond

    def echo(request):
        answer = original(request)
        return {**answer, **extra} if request["role"] == "literature" else answer

    monkeypatch.setitem(globals(), "respond", echo)
    folder = project.study.directory / "review/v1"
    if extra == {"role": "literature"}:
        project.advance()
        assert all("role" not in note for note in _load(folder / "readings.json"))
        assert project.store.snapshot()["work"] == "review"
    else:
        with pytest.raises(ValueError, match="literature requires exactly"):
            project.advance()
        assert not (folder / "readings.json").exists()
    assert _load(folder / "reader-1-response.json")["role"] == extra["role"]


def test_failure_exhaustion_and_explicit_fresh_batch(network, tmp_path, monkeypatch):
    project = start(tmp_path)

    def outage(*args):
        raise ValueError("sensitive upstream details")

    with monkeypatch.context() as patch:
        patch.setattr(paper_sources, "search", outage)
        project.advance()
    state = project.store.snapshot()
    assert state["status"] == "waiting" and state["discovery"]["phase"] == "insufficient"
    assert state["discovery"]["round"] == 3 and len(network["calls"]) == 3
    assert "sensitive upstream" not in str(state) and not state["cards"]
    action(project, "retry_search", reason="Seek controlled studies")
    project.advance()
    assert project.store.snapshot()["discovery"]["phase"] == "ready"
    assert network["calls"][3][1]["payload"]["retry"]["pi_focus"] == "Seek controlled studies"
    assert project.budget.summary()["spent"] == len(network["calls"]) * 120
    assert project.study.audit()["ok"]


@pytest.mark.parametrize("task,bad", [
    ("plan", {"queries": ["https://example.org"], "strategy": "s"}),
    ("select", {"ids": ["made-up"], "reason": "s"}),
    ("read", {"notes": [{"span": "s1-s2", "finding": "x", "limitation": "y"}]}),
    ("read", {"notes": [{"span": "s1", "finding": "x", "limitation": "y"},
                        {"span": "s999999", "finding": "x", "limitation": "y"}]}),
    ("assess", {"ready": True, "question": "claim", "evidence": ["made-up"], "reason": "s", "gap": "g"}),
])
def test_invented_identifiers_or_urls_never_become_evidence(network, tmp_path, monkeypatch, task, bad):
    project = start(tmp_path)
    original = respond
    monkeypatch.setitem(globals(), "respond", lambda r: bad if r["payload"]["discovery_task"] == task else original(r))
    project.advance()
    state = project.store.snapshot()
    assert state["discovery"]["phase"] == "insufficient" and not state["sources"]
    if task == "plan":
        assert not network["search"]
    if task == "select":
        assert not network["read"]
    if task == "read":
        assert not state["discovery"]["papers"][0]["notes"]


def test_reader_cannot_select_a_prior_paper_alongside_a_new_one(network, tmp_path, monkeypatch):
    project = start(tmp_path)
    original = respond

    def include_prior(request):
        data = request["payload"]
        if data["discovery_task"] == "select" and data["round"] == 2:
            assert data["prior_evidence"][0]["id"] == FIRST
            assert FIRST not in {item["id"] for item in data["candidates"]}
            return dict(ids=[REF, FIRST], reason="Read the citation with the earlier paper")
        return original(request)

    monkeypatch.setitem(globals(), "respond", include_prior)
    project.advance()
    state = project.store.snapshot()
    assert state["discovery"]["phase"] == "insufficient" and not state["sources"]
    assert network["read"] == [FIRST]


def test_discovery_prompts_keep_the_identifier_domains_separate():
    def prompt(task):
        return ChatDriver.prepare("literature", {"discovery_task": task})[0]

    assert "only from payload.candidates" in prompt("select")
    assert "one exact key from payload.passages" in prompt("read")
    assert "falsifiable test" in prompt("assess")
    assert "payload.passages" not in prompt("plan")


def test_resume_reuses_frozen_results_after_interruption_before_next_fetch(network, tmp_path, monkeypatch):
    project = start(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(paper_sources, "resolve", lambda _: pytest.fail("interrupt here"))
        with pytest.raises(pytest.fail.Exception, match="interrupt here"):
            project.advance()
    before = len(network["calls"])
    resumed = resume(project)
    resumed.advance()
    assert resumed.store.snapshot()["discovery"]["phase"] == "ready"
    assert len(network["calls"]) == before + 4 and network["read"] == [FIRST, REF]
    assert network["search"] == ["controls 1", "controls 2"]


def test_unknown_model_attempt_never_replayed(network, tmp_path, monkeypatch):
    project = start(tmp_path)

    def fail(*args):
        raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(ChatDriver, "complete_json", fail)
        with pytest.raises(RuntimeError):
            project.advance()
    with pytest.raises(ValueError, match="Unsettled"):
        resume(project).advance()
    assert not any(network.values())


def test_article_endpoint_only_serves_verified_extractions(network, tmp_path):
    project = start(tmp_path)
    project.advance()
    with serve(project.store, port=0, apply=transition, enrich=project.enrich, reports=project.reports) as server:
        def get(identifier):
            connection = HTTPConnection(server.host, timeout=5)
            try:
                connection.request("GET", server.base + "api/papers/" + identifier)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            assert get(FIRST) == (200, {"text": corpus(paper(FIRST))["text"]})
            assert get(SECOND)[0] == get("../state.json")[0] == 404
            entry = project.store.snapshot()["discovery"]["papers"][0]
            (project.study.directory / entry["artifact"]).write_text("changed")
            assert get(FIRST)[0] == 503
        finally:
            server.shutdown()
            thread.join()


def test_only_partial_extractions_never_force_review(network, tmp_path, monkeypatch):
    project = start(tmp_path)
    monkeypatch.setattr(paper_sources, "read", lambda item: dict(corpus(item), complete=False))
    original = respond

    def partial(request):
        if request["payload"].get("discovery_task") == "select" and request["payload"]["round"] == 3:
            return dict(ids=[], reason="Nothing relevant left")
        return original(request)

    monkeypatch.setitem(globals(), "respond", partial)
    project.advance()
    state = project.store.snapshot()
    assert state["status"] == "waiting" and state["discovery"]["round"] == 3
    assert state["discovery"]["phase"] == "insufficient" and not state["cards"]
    assert "review/discovery/brief.json" not in project.study.status()["artifacts"]


def test_unavailable_text_does_not_promote_an_abstract(network, tmp_path, monkeypatch):
    project = start(tmp_path)

    def unavailable(item):
        raise ValueError("private transport detail")

    monkeypatch.setattr(paper_sources, "read", unavailable)
    original = respond

    def choose_next(request):
        if request["payload"].get("discovery_task") == "select":
            return dict(ids=[request["payload"]["candidates"][0]["id"]], reason="Next")
        return original(request)

    monkeypatch.setitem(globals(), "respond", choose_next)
    project.advance()
    state = project.store.snapshot()
    assert not state["sources"] and state["discovery"]["phase"] == "insufficient"
    assert all(p["status"] == "failed" and "notes" not in p for p in state["discovery"]["papers"])
    assert "private transport detail" not in str(state)


def test_reader_limit_stops_before_dispatch_or_search(network, tmp_path):
    project = start(tmp_path, launch=False)
    team = project.store.snapshot()["team"]
    team["limits"]["reader"] = 1
    action(project, "launch", team=team, team_version=1)
    project.advance()
    state = project.store.snapshot()
    assert not any(network.values()) and project.budget.summary()["spent"] == 0
    assert state["work"] == "team" and state["status"] == "waiting"
