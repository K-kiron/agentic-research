"""Exercise adaptive review with a real archive, ledger and router, without external requests."""

import json
from threading import Event, Thread

import pytest
from test_independent_panel import _CONFIG, _PROFILES, models, prepare, respond  # noqa: F401
from test_isolated_lab import lab  # noqa: F401
from test_paper_research import author, library  # noqa: F401
from test_paper_workflow import command, desk, done  # noqa: F401
from test_workspace_server import request

from agentic_research import paper_sources
from agentic_research.core import _atomic
from agentic_research.paper_workflow import PaperDesk, PaperError
from agentic_research.workspace_lab import digest
from agentic_research.workspace_server import serve

_TERMS = ("burst arrivals", "scheduler controls", "record dependence")
_TOPICS = ("spillover", "dropout", "variability")
_PAPERS = {f"{term} {topic}": f"2502.000{i+1}{j+1}"
           for i, term in enumerate(_TERMS) for j, topic in enumerate(_TOPICS)}


def checks(sources):
    return [dict(claim=f"C{i}", verdict="qualifies", refs=[source["id"]], reason="Sparse arrivals.")
            for i, source in enumerate(sources, 1)]


def investigate(data):
    task = data.get("reading_task")
    if task == "adapt":
        i = next(i for i, m in enumerate(_CONFIG) if m["strategy"] == data["research_strategy"]["guidance"])
        comparisons = checks(data["own_sources"])
        j = len(comparisons)
        if j == 3:
            return dict(decision="sufficient", target="C3", reason="All paragraphs compared.",
                        checks=comparisons, gap=None)
        query = f"{_TERMS[i]} {_TOPICS[j]}"
        return dict(decision="search", target=f"C{j+1}", reason="Change the control condition.",
                    gap=dict(question="Does the contrast survive matched controls?", queries=[query]),
                    checks=comparisons)
    if task:
        return author(data)
    result = respond(data)
    if data.get("independent_report"):
        sources = data["evidence"]["sources"]
        result.update(refs=[source["id"] for source in sources], checks=checks(sources))
    if "previous" in data:
        result["draft"]["sections"]["related_work"][0]["text"] = "Delay depends on the control condition."
    return result


def start_from(fixture, monkeypatch, *, prior_panel=False):
    session, log, approved = prepare(fixture, monkeypatch)
    if prior_panel:
        session.command(command(approved, "investigate", reviewers=_CONFIG))
        approved = session.command(command(done(session), "approve", "Report the opposing controls."))
    log.update(respond=investigate, searches=[], reads=[], models=[], requests=[])

    def search(query, limit):
        log["searches"].append(query)
        pid = _PAPERS[query]
        return [dict(id=pid, title="Queue controls", abstract="Sparse arrivals",
                     url=f"https://arxiv.org/abs/{pid}v1", index="arXiv")]

    def fetch(paper):
        pid = paper["id"]
        log["reads"].append(pid)
        return dict(format="html", url=f"https://arxiv.org/html/{pid}v1", complete=True,
                    text=f"Matched waits changed for sample {pid}.\n" + "Unquoted adaptive body. " * 60)

    monkeypatch.setattr(paper_sources, "search", search)
    monkeypatch.setattr(paper_sources, "read", fetch)
    return session, log, approved


def assert_isolated(log, panel):
    payloads = [item["payload"] for item in log["requests"]]
    writer = next(i for i, p in enumerate(payloads) if "previous" in p)
    for i, profile in enumerate(_PROFILES):
        own = [p for m, p in zip(log["models"][:writer], payloads) if m == profile]
        plans = [p for p in own if p.get("reading_task") == "adapt"]
        assert [len(p["history"]) for p in plans] == [0, 1, 2, 3]
        assert [len(p["own_sources"]) for p in plans] == [0, 1, 2, 3]
        assert all("sources" not in p["evidence"] for p in plans)
        assert plans[0]["uncovered"] == ["C1", "C2", "C3"]
        target = plans[0]["targets"][0]
        assert target["priority"] and "L3A" in target["refs"]
        assert plans[-1]["guidance"] == "Pursue the missing controls."
        private = json.dumps(own)
        assert "Sealed " not in private
        for query, pid in _PAPERS.items():
            if not query.startswith(_TERMS[i]):
                assert query not in private and pid not in private
        final = next(p for m, p in zip(log["models"][writer+1:], payloads[writer+1:]) if m == profile)
        assert final["own_report"] == panel["reports"][i] and len(final["own_sources"]) == 3
        assert "reviews" not in final


def assert_article(project, ref, citation):
    session = PaperDesk(project, archived=True)
    with serve(project.store, port=0, apply=None, enrich=project.enrich, reports=None, paper=session) as srv:
        worker = Thread(target=srv.serve_forever, args=(.02,))
        worker.start()
        try:
            status, body = request(srv, "api/paper/article/" + ref)
            assert status == 200
            assert json.loads(body)["text"].startswith(citation["quote"], citation["offset"])
        finally:
            srv.shutdown()
            worker.join()


def test_extend_from_approved_panel_keeps_versions_isolated_and_cites_all_rounds(library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch, prior_panel=True)
    project = session.project
    original = session.independent_path.read_bytes()
    old_html = session.file("paper.html")
    before = project.store.snapshot()
    charges = project.budget.summary()["requests"]
    start = command(approved, "investigate", reviewers=_CONFIG, budget=1)
    session.command(start)
    gaps = done(session)
    assert gaps["phase"] == "gaps" and not gaps["independent"]["revealed"]
    trails = gaps["independent"]["trails"]
    assert all(t["status"] == "needs_pi" and t["used"] == t["budget"] == 1 for t in trails)
    assert len(trails) == len(log["requests"]) == 3 and not log["searches"] and not log["reads"]
    assert session.file("paper.html") == old_html
    for invalid in [start, command(gaps, "approve", "Override."), command(gaps, "resume"),
                    command(gaps, "extend", budget=20), command(gaps, "conclude")]:
        with pytest.raises(PaperError):
            session.command(invalid)
    session = PaperDesk(project, archived=True)
    assert session.snapshot()["phase"] == "gaps" and len(log["requests"]) == 3
    session.command(command(gaps, "extend", "Pursue the missing controls.", budget=20))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    panel = view["independent"]
    assert panel["adaptive"] and panel["revealed"] and len(panel["reports"]) == 3
    assert all(t["status"] == "sufficient" and len(t["rounds"]) == 3 and t["used"] == 19
               for t in panel["trails"])
    assert sorted(log["searches"]) == sorted(_PAPERS)
    assert sorted(log["reads"]) == sorted(_PAPERS.values())
    assert panel["coverage"]["covered"] == 3 and panel["coverage"]["verified"] == 9

    assert_isolated(log, panel)
    assert project.budget.summary()["requests"] == charges + len(log["requests"])
    assert session.file("paper.html") == old_html == session.file("v3.html")
    assert session.independent_path.read_bytes() == original
    ids = {ref for report in panel["reports"] for ref in report["refs"]}
    citations = view["drafts"][-1]["citations"]
    assert len(ids) == 9 and ids <= citations.keys()
    ref = max(ids, key=lambda k: int(k[1:-1]))
    assert int(ref[1:-1]) >= 10
    assert_article(project, ref, citations[ref])
    approved = session.command(command(view, "approve", "Limit the comparison to matched controls."))
    history = session.file("history.json")
    assert b"Unquoted adaptive body" not in history and b"Unquoted body" not in history
    session = PaperDesk(project, archived=True)
    assert session.file("history.json") == history
    assert session.file("v3.html") == old_html
    assert session.file("paper.html") == session.file("v4.html") != old_html
    # Reopening a finished adaptive review must preserve precisely the last approved export.
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=1))
    assert done(session)["phase"] == "gaps"
    assert PaperDesk(project, archived=True).file("history.json") == history
    assert sorted(log["searches"]) == sorted(_PAPERS)
    assert project.store.snapshot() == before and len(log["runs"]) == 2
    session.independent_path.write_bytes(original + b" ")
    with pytest.raises(ValueError):
        PaperDesk(project, archived=True).snapshot()


def test_report_retry_names_invalid_field_without_repeating_retrieval(library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch)
    errors = {"recommendation": "minor revision", "comment": "Two\nlines", "request": "bad\u00a0space"}
    attempts = []

    def report(data):
        result = investigate(data)
        if data.get("independent_report"):
            field = list(errors)[len(attempts) // 2]
            attempts.append(data)
            if not data.get("correction"):
                result[field] = errors[field]
        return result

    log["respond"] = report
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=30))
    view = done(session)
    assert view["phase"] == "decision" and len(attempts) == 6
    for field, first, retry in zip(errors, attempts[::2], attempts[1::2], strict=True):
        assert field in retry["correction"] and errors[field] not in retry["correction"]
        assert retry["evidence"] == first["evidence"] and retry["prior_checks"] == first["prior_checks"]
    assert "accept, revise, reject" in attempts[1]["correction"]
    assert "printable" in attempts[3]["correction"] and "printable" in attempts[5]["correction"]
    assert len(log["searches"]) == len(log["reads"]) == 9


def test_pi_may_close_gaps_but_not_override_unsupported_citations(library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch)

    def escalate(data):
        result = investigate(data)
        if data.get("reading_task") == "adapt" and data["history"]:
            result.update(decision="pi", gap=None, reason="No matched controls for the remaining claims.")
        if "own_report" in data:
            result["audit"]["citations"] = "unsupported"
        return result

    log["respond"] = escalate
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=30))
    gaps = done(session)
    assert gaps["phase"] == "gaps"
    panel = gaps["independent"]
    assert not panel["reports"] and not panel["revealed"]
    assert [p["missing"] for p in panel["pending"]] == [["C2", "C3"]] * 3
    assert len(log["searches"]) == 3
    with pytest.raises(PaperError):
        session.command(command(gaps, "conclude", "No further evidence.", budget=1))
    session.command(command(gaps, "conclude", "Narrow the unsupported claims."))
    view = done(session)
    assert view["phase"] == "decision" and "approve" not in view["actions"]
    assert view["independent"]["coverage"]["covered"] == 1 and view["independent"]["caution"]
    assert len(log["searches"]) == 3
    with pytest.raises(PaperError):
        session.command(command(view, "approve", "Override."))
    assert session.file("paper.html") == session.file("v2.html")
    record = json.loads(session.adaptive_path.read_text(encoding="utf8"))
    row = record["data"]["independent"]["trails"][0]["rounds"][0]
    row["papers"][0]["notes"][0]["offset"] += 1
    record["sha256"] = digest(record["data"])
    _atomic(session.adaptive_path, record)
    with pytest.raises(ValueError):
        PaperDesk(session.project, archived=True).snapshot()


def test_reread_disputed_citation_from_archive_with_fresh_passages(library, monkeypatch):  # noqa: F811
    session, log, approved = prepare(library, monkeypatch)

    def flag(data):
        result = respond(data)
        if "own_report" in data:
            result.update(recommendation="revise", request="Recheck L3A against the full article.")
            result["audit"]["citations"] = "unsupported"
        return result

    log["respond"] = flag
    session.command(command(approved, "investigate", reviewers=_CONFIG))
    disputed = done(session)
    assert disputed["phase"] == "decision" and "approve" not in disputed["actions"]
    original = session.article("L3A")

    def reread(data):
        if data.get("reading_task") == "adapt":
            if not data["history"]:
                return dict(decision="reread", target="C1", ref="L3A", gap=None,
                            reason="Inspect the disputed attribution.", checks=[])
            return dict(decision="pi", target="C2", gap=None, reason="Missing controls.",
                        checks=checks(data["own_sources"]))
        result = investigate(data)
        if data.get("reading_task") == "read":
            result["notes"][0]["span"] = "s2"
        return result

    log.update(respond=reread, searches=[], reads=[], requests=[])
    session.command(command(disputed, "investigate", reviewers=_CONFIG, budget=10))
    gaps = done(session)
    assert gaps["phase"] == "gaps", gaps["events"][-3:]
    panel = gaps["independent"]
    assert panel["targets"][0]["disputed"] == ["L3A"]
    assert all(not p["disputed"] and p["missing"] == ["C2", "C3"] for p in panel["pending"])
    assert not log["searches"] and not log["reads"]
    ids = set()
    for trail in panel["trails"]:
        row, = trail["rounds"]
        paper, = row["papers"]
        ids.add(paper["source_id"])
        assert not row["searches"] and paper["processed"] == paper["chunks"] == 1
        note, = paper["notes"]
        assert note["span"] == "s2" and original["text"].startswith(note["quote"], note["offset"])
    assert len(ids) == 3 and "L3A" not in ids
    assert session.article("L3A") == original
    plans = [r["payload"] for r in log["requests"] if r["payload"].get("reading_task") == "adapt"]
    assert len(plans) == 6
    for plan in plans:
        if not plan["history"]:
            assert not plan["disputed_passages"]
        else:
            passage, = plan["disputed_passages"]
            assert passage["ref"] == "L3A" and passage["source"] in ids
            assert passage["quote"] in passage["context"]["text"]
    # Recomputing the envelope checksum cannot turn another manuscript into the cited article.
    record = json.loads(session.adaptive_path.read_text(encoding="utf8"))
    record["data"]["independent"]["trails"][0]["disputed_hashes"]["L3A"] = "0" * 64
    record["sha256"] = digest(record["data"])
    _atomic(session.adaptive_path, record)
    with pytest.raises(ValueError):
        PaperDesk(session.project, archived=True).snapshot()


def test_guidance_reopens_only_the_seat_with_a_conflict(library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch)

    def conflict(data):
        result = investigate(data)
        if data.get("reading_task") == "adapt" and data["history"]:
            if data["research_strategy"]["guidance"] == _CONFIG[0]["strategy"]:
                # A request to keep searching must yield to the unresolved contradiction.
                result["checks"][0]["verdict"] = "contradicts"
                if data["guidance"]:
                    result.update(decision="pi", gap=None, reason="The controls still differ.")
            else:
                result.update(decision="sufficient", gap=None, checks=checks(data["own_sources"] * 3))
        return result

    log["respond"] = conflict
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=12))
    gaps = done(session)
    assert gaps["phase"] == "gaps"
    panel = gaps["independent"]
    assert panel["pending"][0]["disputed"] == ["C1"]
    assert [t["status"] for t in panel["trails"]] == ["needs_pi", "sufficient", "sufficient"]
    count = len(log["requests"])
    session.command(command(gaps, "extend", "Compare the control conditions.", budget=2))
    updated = done(session)
    assert updated["phase"] == "gaps"
    assert [t["budget"] for t in updated["independent"]["trails"]] == [14, 12, 12]
    assert log["models"][count:] == [_PROFILES[0]]
    assert len(log["searches"]) == 3


def test_restart_mid_round_preserves_budget_and_does_not_replay_search(library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch)
    entered, release = Event(), Event()

    def pause(data):
        if data.get("reading_task") == "read":
            entered.set()
            assert release.wait(15)
        return investigate(data)

    log["respond"] = pause
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=7))
    try:
        assert entered.wait(20)
        session.close()
    finally:
        release.set()
    restored = PaperDesk(session.project, archived=True)
    paused = restored.snapshot()
    assert paused["phase"] == "blocked" and len(log["reads"]) == len(log["searches"]) == 1
    log["respond"] = investigate
    restored.command(command(paused, "resume"))
    view = done(restored)
    assert view["phase"] == "gaps"
    assert all(t["used"] == 7 for t in view["independent"]["trails"])
    assert len(log["reads"]) == len(set(log["reads"])) == 3
    assert len(log["searches"]) == len(set(log["searches"])) == 3


def test_invalid_allowance_and_unsettled_charges_prevent_search(library, monkeypatch):  # noqa: F811
    session, log, previous = start_from(library, monkeypatch)
    for budget in (0, -1, True, 1.5, "10", 10001):
        with pytest.raises(PaperError):
            session.command(command(previous, "investigate", reviewers=_CONFIG, budget=budget))
    assert not session.adaptive_path.exists() and not log["requests"]
    session.project.budget.reserve("lost-receipt", "judge", 10)
    session.project.budget.settle("lost-receipt", None)
    session.command(command(previous, "investigate", reviewers=_CONFIG, budget=30))
    blocked = done(session)
    assert blocked["phase"] == "blocked" and "预算" in blocked["message"]
    assert not log["requests"] and not log["searches"]
