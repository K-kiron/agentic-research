"""Follow original discovery extracts through the claim desk and approved exports."""

from hashlib import sha256
import json

import pytest
from test_claim_workflow import audit
from test_isolated_lab import lab  # noqa: F401
from test_paper_evidence import save  # noqa: F401
from test_paper_workflow import answer, command, desk, done  # noqa: F401

from agentic_research import paper_research, paper_workflow
from agentic_research.discovery import article_text
from agentic_research.paper_evidence import build_evidence
from agentic_research.paper_workflow import PaperDesk


@pytest.fixture
def store(desk):  # noqa: F811
    return desk[0].project.store


_QUOTE = "Paired waits dropped."
_OTHER = "Private context outside the supplied excerpts."
_ID = "2401.00002"
_FILE = "review/discovery/v1/r1/article-0.json"


def prepared(store, write, status, *, clipped=False):
    # Split citations are in notebook order, not necessarily article order.
    if clipped:
        notes = [f"{i} " + "🕗 Previous material " * 10 for i in range(8)] + [_QUOTE]
    else:
        notes = ["  🕓 Queue model for a simulation.", "   🕗 " + _QUOTE + "  "]
    body = _QUOTE + _OTHER + " Other material. ".join(reversed(notes))
    text = "\n".join(notes)
    brief = json.loads((store.root / "study/brief.json").read_bytes())
    item = brief["sources"][0]
    item["url"] = "https://arxiv.org/html/" + _ID + "v1"
    paper = dict(id=_ID, title=item["title"], status=status,
                 notes=[dict(offset=body.rindex(q), quote=q) for q in notes])
    discovery = dict(papers=[dict(paper, source_id="local", artifact=_FILE, text_url=item["url"])])
    write("review/discovery/brief.json", brief)
    write("review/discovery/context.json", dict(papers=dict(local=paper)))
    write(item["path"], text)
    write(_FILE, dict(result=dict(text=body, url=item["url"], complete=status == "read")))
    cards = store.snapshot()["cards"]
    cards[0]["quote"] = _QUOTE
    selection = json.loads((store.root / "study/review/lab/selection.json").read_bytes())
    write("review/lab/selection.json", dict(selection, card=cards[0]))
    write("review/v1/cards.json", cards)
    store.publish("discovery.ready", "saved", patch=dict(discovery=discovery, cards=cards, sources=[
        dict(id="local", title=item["title"], excerpt=text[:900])]))
    return body


def write_paper(session, log, *, legacy=False):
    def respond(data):
        if data.get("claim_task") == "audit":
            result = audit(data)
            if not legacy:
                for row, check in zip(data["units"], result["checks"], strict=True):
                    if row["section"] == "related_work":
                        check["claims"][0]["passages"] = ["S1.2"]
            return result
        reply = answer(data)
        if "focus" not in data:
            reply.get("draft", reply)["quotes"]["S1"] = _QUOTE
        return reply

    log["respond"] = respond
    session.command(command(session.snapshot(), claim_budget=24))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-3:]
    return session.command(command(view, "approve", "Keep the comparison within the archived conditions."))


@pytest.mark.parametrize("status", ["partial", "read"])
def test_discovered_passage_links_survive_export_and_reopen(desk, store, save, status):  # noqa: F811
    body = prepared(store, save, status)
    session, log = desk
    before = store.snapshot()
    approved = write_paper(session, log)
    assert before == store.snapshot() and len(log["runs"]) == 2
    expected = sha256(body.encode()).hexdigest()
    assert _OTHER not in json.dumps(approved)
    for draft in approved["drafts"]:
        citation = draft["citations"]["S1"]
        assert citation == dict(offset=body.rindex(_QUOTE), quote=_QUOTE, sha256=expected)
        related, = [row for row in draft["claim_rows"] if row["section"] == "related_work"]
        link, = related["claims"][0]["links"]
        assert link["status"] == status and link["kind"] == "article excerpts"
        assert link["sha256"] == expected and link["paper_id"] == _ID
        assert article_text(store, _ID).startswith(link["quote"], link["offset"])
        assert link["offset"] == body.index("   🕗")
    reopened = PaperDesk(session.project, archived=True)
    for name in ("paper.html", "paper.md", "history.json"):
        document = reopened.file(name)
        assert document == session.file(name) and _OTHER.encode() not in document
        assert expected.encode() in document
    assert f"offset {body.rindex(_QUOTE)}".encode() in reopened.file("paper.html")
    if status == "partial":
        assert b"Partial extraction" in reopened.file("paper.md")
    # Even a change outside the selected passage must invalidate a new approval.
    url = before["discovery"]["papers"][0]["text_url"]
    save(_FILE, dict(result=dict(text=body + " changed", url=url, complete=status == "read")))
    with pytest.raises(ValueError):
        reopened.file("paper.html")


def test_legacy_excerpts_keep_their_original_downloads(desk, store, save, monkeypatch):  # noqa: F811
    prepared(store, save, "read")
    session, log = desk
    build = paper_workflow.build_evidence

    def original(store):
        evidence = build(store)
        for source in evidence["sources"]:
            source.pop("discovery", None)
        return evidence

    with monkeypatch.context() as local:
        local.setattr(paper_workflow, "build_evidence", original)
        write_paper(session, log, legacy=True)
        files = {name: session.file(name) for name in ("paper.html", "paper.md", "history.json")}
    reopened = PaperDesk(session.project, archived=True)
    assert all(reopened.file(name) == data for name, data in files.items())


def test_clipped_notebook_and_later_research_preserve_prior_locations(store, save):  # noqa: F811
    body = prepared(store, save, "read", clipped=True)
    paper, = store.snapshot()["discovery"]["papers"]
    text = "\n".join(note["quote"] for note in paper["notes"])
    evidence = build_evidence(store)
    source, = evidence["sources"]
    assert source["excerpt"] == text[-1500:].strip()
    assert source["discovery"]["offsets"][0] == paper["notes"][0]["offset"] + len(text) - len(source["excerpt"])
    draft = answer({"paper_version": 1})
    draft["quotes"]["S1"] = _QUOTE
    s = dict(drafts=[])
    paper_workflow._submit(s, draft, [], evidence)
    version, = s["drafts"]
    assert version["citations"]["S1"]["offset"] == body.rindex(_QUOTE)
    s["research"] = dict(rounds=[])
    assert paper_research.version_inputs(s, evidence, version) == evidence
