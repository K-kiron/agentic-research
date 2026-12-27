"""Integrate PI-authorized literature rounds with the actual writing and review journal."""

from hashlib import sha256
import json
from threading import Event, Thread

import pytest
from test_isolated_lab import lab  # noqa: F401
from test_paper_workflow import answer, command, desk, done  # noqa: F401
from test_workspace_server import request

from agentic_research import paper_sources, paper_research
from agentic_research.core import _atomic
from agentic_research.paper_evidence import check_draft
from agentic_research.paper_workflow import PaperDesk, PaperError
from agentic_research.workspace_lab import digest
from agentic_research.workspace_server import serve

_QUOTE = "Delay decreased under sparse arrivals."
_GAP = dict(question="Which queue control is closest?", queries=["queue controls"])


def author(data):
    task = data.get("reading_task")
    if task == "plan":
        return dict(rationale="A reading note cannot establish priority.", gap=_GAP)
    if task == "select":
        return dict(ids=[data["candidates"][0]["id"]], reason="Matched delay outcome.")
    if task == "read":
        return dict(notes=[dict(span="s1", finding="Delay fell.", limitation="Sparse arrivals.")])
    if task == "compare":
        key = data["papers"][0]["source_id"]
        return dict(comparisons=[dict(id=key, relation="qualifies", comparison="Different load.",
                                      limitation="Arrival patterns differ.")],
                    closest=key, novelty="Overlap on delay.", unresolved="No priority assessment.")
    if "focus" in data:
        gap = None
        if data["paper_version"] == 3 and "Inference" in data["focus"]:
            gap = dict(question="Are there saturation tests?", queries=["saturated queues"])
        return dict(answer(data), gap=gap, audit=dict(citations="verified", novelty="bounded",
                                                     reason="The cited comparison is limited to delays."))
    result = answer(dict(data, paper_version=1))
    draft = result.get("draft", result)
    related = draft["sections"]["related_work"]
    for source in data["evidence"]["sources"]:
        if source["kind"] == "full text":
            related[0]["refs"].append(source["id"])
            draft["quotes"][source["id"]] = _QUOTE
    related[0]["text"] = "Paired studies differ in load." + " Scope differs." * data["paper_version"]
    return result


@pytest.fixture
def library(desk, monkeypatch):  # noqa: F811
    session, log = desk
    log.update(searches=[], reads=[])

    def search(query, limit):
        log["searches"].append(query)
        pid = "2401.00001" if query == "queue controls" else "2401.00002"
        return [dict(id=pid, title="Queue study", abstract="Sparse arrivals",
                     url="https://arxiv.org/abs/" + pid + "v2", index="arXiv")]

    def fetch(paper):
        log["reads"].append(paper["id"])
        return dict(format="html", url=paper["url"].replace("/abs/", "/html/"),
                    text=_QUOTE + "\n" + "Unpublished full article material. " * 70, complete=True)

    monkeypatch.setattr(paper_sources, "search", search)
    monkeypatch.setattr(paper_sources, "read", fetch)
    return session, log


def test_extend_an_approved_article_and_verify_separate_versions(library):
    session, log = library
    project = session.project
    before = project.store.snapshot()
    session.command(command(session.snapshot()))
    previous = session.command(command(done(session), "approve", "Original review complete."))
    old = session.path.read_bytes()
    html = session.file("paper.html")
    assert previous["approved_version"] == 2 and log["searches"] == []
    log.update(respond=author)
    start = command(previous, "explore")
    with serve(project.store, port=0, apply=None, enrich=project.enrich, reports=None, paper=session) as srv:
        worker = Thread(target=srv.serve_forever, args=(.02,))
        worker.start()
        try:
            assert request(srv, "api/paper", "POST", json.dumps(start))[0] == 403
            assert not log["searches"]
            session.command(start)
            with pytest.raises(PaperError):
                session.command(start)
            view = done(session)
            assert view["phase"] == "decision", view["events"][-3:]
            assert view["approved_version"] == 2
            assert session.file("paper.html") == session.file("v2.html") == html
            assert log["searches"] == ["queue controls", "saturated queues"]
            assert log["reads"] == ["2401.00001", "2401.00002"]
            assert view["drafts"][2]["source_ids"] == ["S1", "L1A"]
            assert view["drafts"][3]["source_ids"] == ["S1", "L1A", "L2A"]
            assert view["research"]["rounds"][1]["origin"] == "v3-r3"
            assert b"L2A" not in session.file("v3.html")
            assert b"L2A" in request(srv, "paper/v4.html")[1]
            status, body = request(srv, "api/paper/article/L1A")
            assert status == 200
            article = json.loads(body)
            assert article["text"].startswith(_QUOTE) and article["offsets"] == [dict(offset=0, quote=_QUOTE)]
            assert request(srv, "api/paper/article/L1A", headers={"Origin": "https://example.org"})[0] == 403
            assert request(srv, "api/paper/article/../paper.json")[0] == 404
            assert "Unpublished full article material" not in json.dumps(view)
            approved = session.command(command(view, "approve", "Confirmed scope."))
            assert approved["approved_version"] == 4 and approved["actions"] == ["investigate", "audit"]
            assert session.file("paper.html") == session.file("v4.html")
            history = session.file("history.json")
            assert b"Unpublished full article material" not in history
            exported = json.loads(history)
            assert exported["evidence"]["sources"][-1]["id"] == "L2A"
            latest = exported["session"]["drafts"][-1]
            assert latest["citations"]["L2A"]["quote"] == _QUOTE
            bad = latest["draft"]
            bad["sections"]["related_work"][0]["refs"].remove("L2A")
            with pytest.raises(ValueError, match="all verified"):
                check_draft(bad, exported["evidence"])
            bad["title"] = "First ever study of delays"
            with pytest.raises(ValueError, match="originality"):
                check_draft(bad, exported["evidence"])
            assert session.path.read_bytes() == old
            assert project.store.snapshot() == before and len(log["runs"]) == 2
        finally:
            srv.shutdown()
            worker.join()
    restored = PaperDesk(project, archived=True)
    assert restored.file("history.json") == history
    data = json.loads(restored.supplement.read_text(encoding="utf8"))["data"]
    paper = data["research"]["rounds"][0]["papers"][0]
    paper["text"] = paper["text"].replace("Delay", "Noise")
    paper["sha256"] = sha256(paper["text"].encode()).hexdigest()
    _atomic(restored.supplement, dict(data=data, sha256=digest(data)))
    with pytest.raises(ValueError):
        PaperDesk(project).file("paper.html")


def test_unavailable_papers_do_not_become_citations(library, monkeypatch):
    session, log = library
    log["respond"] = author

    def missing(paper):
        raise ValueError("provider detail")

    monkeypatch.setattr(paper_sources, "read", missing)
    session.command(command(session.snapshot(), "explore"))
    view = done(session)
    assert view["phase"] == "decision" and view["research"]["caution"]
    assert [p["id"] for p in view["sources"]] == ["S1"]
    assert log["searches"] == ["queue controls"]
    assert "provider detail" not in json.dumps(view)
    with pytest.raises(PaperError):
        session.command(command(view, "approve"))
    with pytest.raises(PaperError):
        session.article("L1A")


def test_reader_restart_does_not_repeat_completed_search_or_fetch(library):
    session, log = library
    entered, release = Event(), Event()

    def pause(data):
        if data.get("reading_task") == "read":
            entered.set()
            assert release.wait(15)
        return author(data)

    log["respond"] = pause
    session.command(command(session.snapshot(), "explore"))
    try:
        assert entered.wait(20)
        session.close()
    finally:
        release.set()
    restored = PaperDesk(session.project, archived=True)
    view = restored.snapshot()
    assert view["phase"] == "blocked"
    log["respond"] = author
    restored.command(command(view, "resume"))
    assert done(restored)["phase"] == "decision"
    assert log["reads"] == ["2401.00001"] and log["searches"] == ["queue controls"]


def test_author_can_defer_during_writing_without_issuing_a_provisional_draft(library):
    session, log = library

    def defer(data):
        if data.get("reading_task") == "plan":
            return dict(rationale="Assess while writing.", gap=None)
        if not data.get("reading_task") and not data["evidence"]["literature"]:
            return dict(gap=_GAP)
        return author(data)

    log["respond"] = defer
    session.command(command(session.snapshot(), "explore"))
    view = done(session)
    assert view["phase"] == "decision" and len(view["drafts"]) == 2
    assert view["drafts"][0]["source_ids"] == ["S1", "L1A"]
    assert view["drafts"][0]["citations"]["L1A"]["offset"] == 0
    assert log["searches"] == ["queue controls"]
    assert len([r for r in log["requests"] if r["role"] == "judge"]) == 6


def test_revisit_cited_full_text_for_new_review_question_without_rewriting_earlier_evidence(library):
    session, log = library

    def respond(data):
        if not data.get("reading_task"):
            context = data["passage_context"]["L1A"][0]
            assert context["start"] == 0 and context["text"].startswith(_QUOTE + "\nUnpublished")
            assert len(context["text"]) <= len(_QUOTE) + 220
        if data.get("reading_task") == "read" and data.get("revisit"):
            assert data["revisit"] == "L1A"
            return dict(notes=[dict(span="s2", finding="Additional context.", limitation="One study.")])
        result = author(data)
        if data.get("paper_version") == 1 and "Inference" in data.get("focus", ""):
            result["gap"] = dict(question="Does L1A define its load? Compare other tests.",
                                 queries=["saturated queues"])
        return result

    log["respond"] = respond
    session.command(command(session.snapshot(), "explore"))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-3:]
    assert log["reads"] == ["2401.00001", "2401.00002"]
    first, last = view["drafts"]
    assert first["excerpts"]["L1A"] == _QUOTE
    assert "Unpublished" in last["excerpts"]["L1A"]
    assert len(session.article("L1A")["offsets"]) == 2
    assert "passage_context" not in json.dumps(view)
    assert session.file("v1.html") and session.file("v2.html")
    reread, = view["research"]["rounds"][1]["rechecks"]
    assert reread["processed"] == reread["chunks"] == 1 and "text" not in reread
    s, base = session._load()
    s["research"]["rounds"][1]["rechecks"][0]["notes"][0]["offset"] += 1
    paper_research.version_inputs(s, base, s["drafts"][0])
    with pytest.raises(ValueError):
        paper_research.evidence_for(base, s["research"])


def test_query_budget_survives_interruptions_and_does_not_send_on_stop(library, monkeypatch):
    session, log = library
    entered, release = Event(), Event()

    def pause(query, limit):
        entered.set()
        assert release.wait(20)
        return []

    log["respond"] = author
    monkeypatch.setattr(paper_sources, "search", pause)
    session.command(command(session.snapshot(), "explore"))
    try:
        assert entered.wait(15)
        session.command(command(session.snapshot(), "stop"))
    finally:
        release.set()
    assert done(session)["phase"] == "stopped"
    assert not log["reads"] and len(log["requests"]) == 1
    assert json.loads(session.supplement.read_text(encoding="utf8"))["data"]["research"]["search"] == 1


@pytest.mark.parametrize("key,value", [("citations", "unsupported"), ("novelty", "overstated")])
def test_bad_attribution_or_priority_blocks_approval_even_when_reviewer_accepts(key, value):
    review = dict(recommendation="accept", audit={key: value})
    assert not paper_research.can_approve(dict(reviews=[review]*3))
