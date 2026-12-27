"""Offline checks for reviewer isolation across model requests, PI decisions and archived papers."""

import json

import pytest
import test_isolated_lab
from test_isolated_lab import lab  # noqa: F401
from test_paper_research import author, library  # noqa: F401
from test_paper_workflow import answer, command, desk, done  # noqa: F401

from agentic_research import paper_sources
from agentic_research import reviewer_search
from agentic_research.core import _atomic
from agentic_research.workspace_lab import digest
from agentic_research.llm import ChatDriver
from agentic_research.paper_workflow import PaperDesk, PaperError

_PROFILES = ("amber", "cobalt", "violet")
_QUERIES = ("arrival limits", "routing failures", "sample dependence")
_CONFIG = [dict(profile=p, strategy=f"Investigate {q}.") for p, q in zip(_PROFILES, _QUERIES)]
_IDS = ("2501.00011", "2501.00012", "2501.00013")
_REFS = ("L3A", "L4A", "L5A")


@pytest.fixture(autouse=True)
def models(monkeypatch):
    """Make three additional local routes available before the fixture seals its router."""
    project = test_isolated_lab.Project

    def create(root, *, models, credentials, **kwargs):
        profiles = models["profiles"].copy()
        for profile in _PROFILES:
            profiles[profile] = dict(profiles["main"], model=profile)
        return project(root, models=dict(models, profiles=profiles), credentials=dict.fromkeys(profiles, ""),
                       **kwargs)

    monkeypatch.setattr(test_isolated_lab, "Project", create)


def respond(data):
    if "previous" in data:
        revision = answer(dict(data, paper_version=1))
        draft = revision["draft"]
        paragraph = draft["sections"]["related_work"][0]
        paragraph["text"] = "Queue results depend on load and record selection."
        for source in data["evidence"]["sources"]:
            if source["kind"] == "full text":
                paragraph["refs"].append(source["id"])
                draft["quotes"][source["id"]] = source["excerpt"].splitlines()[-1]
        return revision
    seat = next(i for i, m in enumerate(_CONFIG) if m["strategy"] == data["research_strategy"]["guidance"])
    task = data.get("reading_task")
    if task == "plan":
        return dict(question="What would challenge this result?", queries=[_QUERIES[seat]])
    if task:
        result = author(data)
        if task == "compare" and seat == 0:
            result["comparisons"][0]["relation"] = "contradicts"
        return result
    report = dict(answer(data), recommendation="accept", gap=None,
                  audit=dict(citations="verified", novelty="bounded", reason="Bounded to these records."))
    if data.get("independent_report"):
        report.update(refs=[_REFS[seat]], comment=f"Sealed {_PROFILES[seat]} opinion.",
                      checks=[dict(claim=data["claims"][0]["id"], refs=[_REFS[seat]],
                                   verdict="contradicts" if seat == 0 else "qualifies", reason="Different load.")])
    return report


def prepare(fixture, monkeypatch, *, supplement=False):
    session, log = fixture
    session.command(command(session.snapshot()))
    view = session.command(command(done(session), "approve", "Original approved."))
    if supplement:
        log["respond"] = author
        session.command(command(view, "explore"))
        view = session.command(command(done(session), "approve", "Comparison approved."))
    log.update(respond=respond, searches=[], reads=[], models=[], requests=[])

    def search(query, limit):
        log["searches"].append(query)
        pid = _IDS[_QUERIES.index(query)]
        return [dict(id=pid, title="Queue controls", abstract="Sparse arrivals",
                     url=f"https://arxiv.org/abs/{pid}v1", index="arXiv")]

    def fetch(paper):
        pid = paper["id"]
        log["reads"].append(pid)
        quote = f"The {_PROFILES[_IDS.index(pid)]} cohort had a longer wait."
        return dict(format="html", url=f"https://arxiv.org/html/{pid}v1", complete=True,
                    text=quote + "\n" + "Unquoted body. " * 100)

    send = ChatDriver.complete_json

    def route(driver, system, request):
        log["models"].append(driver.model)
        return send(driver, system, request)

    monkeypatch.setattr(ChatDriver, "complete_json", route)
    monkeypatch.setattr(paper_sources, "search", search)
    monkeypatch.setattr(paper_sources, "read", fetch)
    return session, log, view


def test_independent_retrieval_then_revision_preserves_approved_supplement(library, monkeypatch):  # noqa: F811
    session, log, previous = prepare(library, monkeypatch, supplement=True)
    assert previous["approved_version"] == 4 and "investigate" in previous["actions"]
    assert set(_PROFILES) <= set(previous["review_profiles"])
    project = session.project
    before = project.store.snapshot()
    old = session.file("paper.html")
    originals = {p: p.read_bytes() for p in (session.path, session.supplement)}
    session.command(command(previous, "investigate", reviewers=_CONFIG))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    assert sorted(log["searches"]) == sorted(_QUERIES)
    assert sorted(log["reads"]) == sorted(_IDS)
    panel = view["independent"]
    assert panel["revealed"] and panel["version"] == 4
    assert [r["refs"] for r in panel["reports"]] == [[ref] for ref in _REFS]
    assert panel["coverage"]["verified"] == 3 and panel["coverage"]["contradicts"] == 1
    assert panel["coverage"]["covered"] == 1 < len(panel["coverage"]["claims"])
    assert panel["caution"]
    with pytest.raises(PaperError):
        session.command(command(view, "approve"))
    assert session.file("paper.html") == old == session.file("v4.html")
    assert [r["id"] for r in view["drafts"][-1]["responses"]] == [r["id"] for r in panel["reports"]]
    assert session.article("L5A")["text"].startswith("The violet cohort")

    payloads = [request["payload"] for request in log["requests"]]
    writer = next(i for i, p in enumerate(payloads) if "previous" in p)
    for i, profile in enumerate(_PROFILES):
        blind = [p for model, p in zip(log["models"][:writer], payloads) if model == profile]
        assert {p.get("reading_task") for p in blind} >= {"plan", "select", "read", "compare"}
        assert sum(bool(p.get("independent_report")) for p in blind) == 1
        assert all(p["research_strategy"]["guidance"] == _CONFIG[i]["strategy"] for p in blind)
        packet = json.dumps(blind)
        assert "Delay decreased under sparse arrivals." not in packet and "Sealed " not in packet
        for j in range(3):
            if j != i:
                assert _IDS[j] not in packet and _QUERIES[j] not in packet and _PROFILES[j] not in packet
        assert f"Sealed {profile} opinion." in json.dumps(payloads[writer])
    assert sorted(log["models"][writer+1:]) == sorted(_PROFILES)
    for model, payload in zip(log["models"][writer+1:], payloads[writer+1:], strict=True):
        assert payload["own_report"]["comment"] == f"Sealed {model} opinion."
        assert "reviews" not in payload and json.dumps(payload).count("Sealed ") == 1
    approved = session.command(command(view, "approve", "Opposing evidence addressed."))
    assert approved["approved_version"] == 5
    history = session.file("history.json")
    assert b"Unquoted body" not in history
    assert set(_REFS) <= json.loads(history)["session"]["drafts"][-1]["citations"].keys()
    assert PaperDesk(project, archived=True).file("history.json") == history
    assert all(p.read_bytes() == data for p, data in originals.items())
    assert project.store.snapshot() == before and len(log["runs"]) == 2
    session.supplement.write_bytes(originals[session.supplement] + b" ")
    with pytest.raises(PaperError):
        PaperDesk(project, archived=True).file("paper.html")


def test_invalid_config_is_rejected_before_spending(library, monkeypatch):  # noqa: F811
    session, log, view = prepare(library, monkeypatch)
    for first in [dict(_CONFIG[0], profile="unknown"), dict(_CONFIG[0], strategy=" "),
                  dict(_CONFIG[0], limit=10**12), dict(_CONFIG[0], strategy="sk-1234567890")]:
        with pytest.raises(PaperError):
            session.command(command(view, "investigate", reviewers=[first, *_CONFIG[1:]]))
    with pytest.raises(PaperError):
        session.command(command(view, "investigate", reviewers=_CONFIG[:2]))
    assert not session.independent_path.exists()
    assert not log["searches"] and not log["requests"]


def test_foreign_report_blocks_then_resumes_without_replaying_retrieval(library, monkeypatch):  # noqa: F811
    session, log, previous = prepare(library, monkeypatch)

    def cross_reference(data):
        result = respond(data)
        if data.get("independent_report") and result["refs"] == ["L4A"]:
            result["checks"][0]["refs"] = ["L3A"]
        return result

    log["respond"] = cross_reference
    session.command(command(previous, "investigate", reviewers=_CONFIG))
    paused = done(session)
    assert paused["phase"] == "blocked"
    assert not paused["independent"]["reports"] and not paused["independent"]["revealed"]
    assert "Sealed amber opinion." not in json.dumps(paused)
    assert session.file("paper.html") == session.file("v2.html")
    with pytest.raises(PaperError):
        session.command(command(paused, "approve", "Override"))
    log["respond"] = respond
    restored = PaperDesk(session.project, archived=True)
    restored.command(command(paused, "resume"))
    assert done(restored)["phase"] == "decision"
    assert sorted(log["searches"]) == sorted(_QUERIES)
    assert sorted(log["reads"]) == sorted(_IDS)


def test_pending_charge_stops_the_panel_before_search(library, monkeypatch):  # noqa: F811
    session, log, view = prepare(library, monkeypatch)
    session.project.budget.reserve("lost-receipt", "judge", 10)
    session.project.budget.settle("lost-receipt", None)
    session.command(command(view, "investigate", reviewers=_CONFIG))
    blocked = done(session)
    assert blocked["phase"] == "blocked" and "预算" in blocked["message"]
    assert not log["searches"] and not log["requests"]


def test_search_outage_keeps_uncovered_claims_and_no_invented_support(library, monkeypatch):  # noqa: F811
    session, log, view = prepare(library, monkeypatch)
    monkeypatch.setattr(paper_sources, "search", lambda *_: [])

    def no_matches(data):
        result = respond(data)
        if data.get("independent_report"):
            assert not data["evidence"]["sources"]
            result.update(refs=[], checks=[])
        return result

    log["respond"] = no_matches
    session.command(command(view, "investigate", reviewers=_CONFIG))
    current = done(session)
    assert current["phase"] == "decision"
    coverage = current["independent"]["coverage"]
    assert coverage["gaps"] == 3 and not coverage["covered"] and not coverage["contradicts"]
    with pytest.raises(PaperError):
        session.command(command(current, "approve"))
    record = json.loads(session.independent_path.read_text(encoding="utf8"))
    record["data"]["independent"]["reviewers"][0]["limit"] += 1
    record["sha256"] = digest(record["data"])
    _atomic(session.independent_path, record)
    with pytest.raises(ValueError):
        PaperDesk(session.project).snapshot()


def test_shared_article_keeps_independent_passages_and_one_reference(library, monkeypatch):  # noqa: F811
    session, log, previous = prepare(library, monkeypatch)
    lines = ["Waiting varied by load.", "The control was matched.", "Nearby records overlapped."]
    text = "\n".join(lines) + "\n" + "Other observations. " * 100
    pid = _IDS[0]
    search = paper_sources.search
    monkeypatch.setattr(paper_sources, "search", lambda query, limit: search(_QUERIES[0], limit))
    monkeypatch.setattr(paper_sources, "read", lambda p: dict(
        format="html", url=f"https://arxiv.org/html/{pid}v1", complete=True, text=text))

    def select_different_passage(data):
        result = respond(data)
        if data.get("reading_task") == "read":
            result["notes"][0]["span"] = f"s{_PROFILES.index(log['models'][-1])+1}"
        return result

    log["respond"] = select_different_passage
    session.command(command(previous, "investigate", reviewers=_CONFIG))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    coverage = view["independent"]["coverage"]
    assert coverage["verified"] == coverage["overlap"] == 1
    assert all(row["verified"] == 1 for row in coverage["reviewers"])
    citations = view["drafts"][-1]["citations"]
    assert list(citations) == ["L3A"] and citations["L3A"]["quote"] == lines[-1]
    assert {n["quote"] for n in session.article("L3A")["offsets"]} == set(lines)
    for ref, request in zip(_REFS, log["requests"][-3:], strict=True):
        payload = request["payload"]
        assert payload["own_aliases"] == {ref: "L3A"}
        assert [s["id"] for s in payload["own_sources"]] == [ref]
        assert payload["evidence"]["sources"][-1]["excerpt"] == lines[-1]
        assert "review_aliases" not in payload["evidence"]


def test_exhausted_seat_cannot_consume_peers_allowance_or_loop_on_resume(desk, monkeypatch):  # noqa: F811
    trail = reviewer_search.new(1)
    reviewer_search.apply(trail, reviewer_search.next_step(trail),
                          dict(question="What changes under load?", queries=["load control"]))
    trail["search"] = 2
    session, _ = desk
    messages = []
    monkeypatch.setattr(session, "_save", lambda s, message: messages.append(message))
    state = dict(independent=dict(trails=[trail], reviewers=[dict(name="Referee")], search=2),
                 panel=[{}], phase="running")
    assert session._prepare(state, {}, reviewer_search.next_step(trail), "") is None
    assert reviewer_search.next_step(trail) is None
    assert reviewer_search.coverage([trail])["gaps"] == 1
    assert state["independent"]["search"] == 2 and messages
