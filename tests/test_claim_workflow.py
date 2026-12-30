"""Exercise claim checks through PaperDesk, the real ledger and offline literature fixtures."""

from copy import deepcopy
import json
from threading import Event

import pytest
from test_adaptive_panel import investigate, start_from
from test_independent_panel import _CONFIG, models  # noqa: F401
from test_isolated_lab import lab  # noqa: F401
from test_paper_research import _QUOTE, author, library  # noqa: F401
from test_paper_workflow import answer, command, desk, done  # noqa: F401

from agentic_research import paper_sources
from agentic_research.core import _atomic
from agentic_research.paper_evidence import SECTIONS
from agentic_research.paper_workflow import PaperDesk, PaperError
from agentic_research.workspace_lab import digest

_UNSUPPORTED = "Heavy traffic also improved."
_OPPOSITE = "Delay increased under heavy traffic."
_GAP = dict(question="Does heavy traffic reverse the effect?", queries=["heavy traffic delays"])


def audit(data, missing=_UNSUPPORTED):
    checks = []
    for unit in data["units"]:
        text = unit["text"]
        available = [p for p in data["passages"] if p["ref"] in unit["refs"]
                     and p["id"] in (p["ref"], p["ref"] + ".1")]
        links = [p["id"] for p in available if p["quote"] == text] or [p["id"] for p in available]
        if text == missing:
            claim = dict(text=text, verdict="insufficient", passages=[],
                         reason="The quoted passage does not establish the second comparison.")
        else:
            claim = dict(text=text, verdict="supported", passages=links, reason="Matches the cited conditions.")
        checks.append(dict(id=unit["id"], claims=[claim]))
    return dict(checks=checks)


def repair(data, text):
    draft = deepcopy(data["draft"])
    related = draft["sections"]["related_work"][0]
    related["text"] = text
    for source in data["evidence"]["sources"]:
        if source["kind"] == "full text" and source["id"] not in related["refs"]:
            related["refs"].append(source["id"])
            draft["quotes"][source["id"]] = source["excerpt"].splitlines()[0]
    return dict(draft=draft, reason="Keep only the comparisons warranted by the evidence.")


@pytest.mark.parametrize("pause", [False, True])
def test_invalid_citation_splits_only_the_rejected_batch_even_after_reopen(desk, pause):  # noqa: F811
    session, log = desk
    batches = []

    def respond(data):
        if data.get("claim_task") != "audit":
            return answer(data)
        batches.append([unit["id"] for unit in data["units"]])
        result = audit(data)
        if len(batches) == 1:
            # The first paragraph cites S1. The title may only cite P and R.
            result["checks"][0]["claims"][0]["passages"] = ["S1.1"]
        return result

    log["respond"] = respond
    session.command(command(session.snapshot(), claim_budget=1 if pause else 20))
    view = done(session)
    if pause:
        assert view["phase"] == "evidence" and not view["claims"]["rows"]
        session = PaperDesk(session.project, archived=True)
        session.command(command(session.snapshot(), "fund", "Check the same draft.", claim_budget=19))
        view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    ids = [f"U{i}" for i in range(1, 10)]
    assert batches == [ids[:8], ids[:1], ids[1:8], ids[8:], ids[:8], ids[8:]]
    assert view["claims"]["used"] == len(batches)
    for draft in view["drafts"]:
        assert [row["id"] for row in draft["claim_rows"]] == ids


def test_check_before_review_on_first_draft_automatic_revision_and_pi_revision(desk):  # noqa: F811
    session, log = desk
    before = session.project.store.snapshot()
    charges = session.project.budget.summary()["requests"]

    def narrow(data):
        task = data.get("claim_task")
        if task == "audit":
            return audit(data)
        if task == "plan":
            return dict(decision="narrow", reason="Remove the claim about heavy traffic.", gap=None)
        if task == "repair":
            return repair(data, "The local note concerns queues.")
        result = answer(data)
        if "focus" not in data:
            draft = result.get("draft", result)
            draft["sections"]["related_work"][0]["text"] = "The local note concerns queues. " + _UNSUPPORTED
        return result

    log["respond"] = narrow
    session.command(command(session.snapshot(), claim_budget=40))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    assert len(view["drafts"]) == 2
    session.command(command(view, "revise", "Clarify the unit.", claim_budget=20))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    assert len(view["drafts"]) == 3
    for draft in view["drafts"]:
        assert {r["section"] for r in draft["claim_rows"]} == {"title", *SECTIONS}
        assert _UNSUPPORTED not in json.dumps(draft["claim_rows"])
        assert len(draft["reviews"]) == 3
    payloads = [item["payload"] for item in log["requests"]]
    repairs = [i for i, p in enumerate(payloads) if p.get("claim_task") == "repair"]
    reviews = [i for i, p in enumerate(payloads) if "draft" in p and "focus" in p and "claim_task" not in p]
    assert len(repairs) == 3 and len(reviews) == 9
    for index, first_review in zip(repairs, reviews[::3], strict=True):
        assert any(p.get("claim_task") == "audit" for p in payloads[index+1:first_review])
    for i in reviews:
        review = payloads[i]
        assert _UNSUPPORTED not in json.dumps(review["draft"])
        claims = [claim for row in review["claim_evidence"] for claim in row["claims"]]
        assert claims and all(claim.keys() == {"text", "links"} and claim["links"] for claim in claims)
    assert session.project.budget.summary()["requests"] == charges + len(payloads)
    assert session.project.store.snapshot() == before and len(log["runs"]) == 2


@pytest.mark.parametrize("complete", [True, False])
def test_literal_quote_cannot_carry_a_second_claim_without_its_own_evidence(
        library, monkeypatch, complete):  # noqa: F811
    session, log = library
    fetch = paper_sources.read

    def article(paper):
        doc = fetch(paper)
        if paper["id"] == "2401.00002":
            doc.update(complete=complete, text=doc["text"].replace(_QUOTE, _OPPOSITE))
        return doc

    def supplement(data):
        task = data.get("claim_task")
        if task == "audit":
            return audit(data)
        if task == "plan":
            return dict(decision="search", reason="Check the wider comparison.", gap=_GAP)
        if task == "repair":
            return repair(data, _QUOTE + (" " + _OPPOSITE if complete else ""))
        result = author(data)
        if "sections" in result:
            assert _QUOTE in result["quotes"].values()
            result["sections"]["related_work"][0]["text"] = _QUOTE + " " + _UNSUPPORTED
        elif "draft" in result:
            for source in data["evidence"]["sources"]:
                if source["kind"] == "full text":
                    result["draft"]["quotes"][source["id"]] = source["excerpt"].splitlines()[0]
        return result

    log["respond"] = supplement
    monkeypatch.setattr(paper_sources, "read", article)
    session.command(command(session.snapshot(), "explore", claim_budget=30))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    assert log["searches"] == ["queue controls", *_GAP["queries"]]
    assert log["reads"] == ["2401.00001", "2401.00002"]
    payloads = [r["payload"] for r in log["requests"]]
    read = [p["id"] for p in payloads if p.get("reading_task") == "read"]
    assert read == (log["reads"] if complete else log["reads"][:1])
    rows = view["claims"]["history"][0]["rows"]
    assert next(r for r in rows if r["text"] == _QUOTE)["claims"][0]["verdict"] == "supported"
    assert next(r for r in rows if r["text"] == _UNSUPPORTED)["claims"][0]["verdict"] == "insufficient"
    draft = view["drafts"][0]
    assert _UNSUPPORTED not in json.dumps(draft["claim_rows"])
    assert len(draft["citations"]) == (2 if complete else 1)
    paper, = view["claims"]["rounds"][0]["papers"]
    assert paper["status"] == ("read" if complete else "partial")
    ref = paper["source_id"]
    if complete:
        revised, = [r for r in draft["claim_rows"] if r["text"] == _OPPOSITE]
        link, = [item for item in revised["claims"][0]["links"] if item["ref"] == ref]
        assert link["quote"] == _OPPOSITE
        assert session.article(ref)["text"].startswith(link["quote"], link["offset"])
    else:
        assert ref not in draft["source_ids"]
        with pytest.raises(PaperError):
            session.article(ref)
    assert "Unpublished full article material" not in json.dumps(view)
    session.command(command(view, "approve", "Keep the conditions explicit."))
    assert b"Unpublished full article material" not in session.file("history.json")
    page = session.file("paper.html").decode()
    assert "## Claim evidence" in session.file("paper.md").decode()
    for row in view["drafts"][-1]["claim_rows"]:
        assert f'href="#claim-{row["id"]}"' in page and f'id="claim-{row["id"]}"' in page
        for claim in row["claims"]:
            assert all(f'id="ref-{item["ref"]}"' in page for item in claim["links"])


def test_standalone_audit_cites_neighbor_without_exporting_unused_context(library, monkeypatch):  # noqa: F811
    session, log = library
    fetch = paper_sources.read
    uncited = "Unpublished full article material."

    def article(paper):
        doc = fetch(paper)
        return dict(doc, text="\n  " + _OPPOSITE + "\n" + doc["text"])

    def respond(data):
        if data.get("claim_task") == "audit":
            result = audit(data)
            for unit, check in zip(data["units"], result["checks"], strict=True):
                if unit["text"] == _OPPOSITE:
                    passage, = [p for p in data["passages"] if p["id"] == "L1A.1.before"]
                    check["claims"][0]["passages"] = [passage["id"]]
            return result
        result = author(data)
        if data.get("reading_task") == "read":
            result["notes"][0]["span"] = "s2"
        if "draft" in result:
            result["draft"]["sections"]["related_work"][0]["text"] = _QUOTE + " " + _OPPOSITE
        if "claim_evidence" in data:
            result["gap"] = None
        return result

    monkeypatch.setattr(paper_sources, "read", article)
    log["respond"] = respond
    session.command(command(session.snapshot(), "explore"))
    approved = session.command(command(done(session), "approve", "Keep the workload distinction."))
    assert approved["drafts"][-1]["quotes"]["L1A"] == _QUOTE
    assert session.article("L1A")["offsets"] == [dict(offset=len(_OPPOSITE) + 4, quote=_QUOTE)]
    session.command(command(approved, "audit", "Check the adjacent workload result.", claim_budget=12))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    assert log["reads"] == ["2401.00001"] and log["searches"] == ["queue controls"]
    packets = [r["payload"] for r in log["requests"] if r["payload"].get("claim_task") == "audit"]
    assert any(p["id"] == "L1A.1.after" and uncited in p["quote"] for d in packets for p in d["passages"])
    draft = view["drafts"][-1]
    row, = [r for r in draft["claim_rows"] if r["text"] == _OPPOSITE]
    link, = row["claims"][0]["links"]
    assert (link["id"], link["quote"], link["offset"]) == ("L1A.1.before", _OPPOSITE, 3)
    assert link["sha256"] == draft["citations"]["L1A"]["sha256"]
    assert session.article("L1A")["text"].startswith(link["quote"], link["offset"])
    assert uncited not in json.dumps(view)
    session.command(command(view, "approve", "Both workload conditions are now linked."))
    reopened = PaperDesk(session.project, archived=True)
    history = reopened.file("history.json")
    assert json.loads(history)["session"]["drafts"][-1]["claim_rows"] == draft["claim_rows"]
    for content in (history, reopened.file("paper.html"), reopened.file("paper.md")):
        assert _OPPOSITE.encode() in content and uncited.encode() not in content


def test_approved_adaptive_manuscript_reopens_with_no_bypass_or_export_drift(
        library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch)
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=30))
    previous = session.command(command(done(session), "approve", "Retain the matched comparison."))
    before = session.project.store.snapshot()
    original = session.adaptive_path.read_bytes()
    history = session.file("history.json")
    article = session.file("paper.html")
    prior = json.loads(history)["session"]["drafts"][-1]
    disputed = prior["draft"]["sections"]["related_work"][0]["text"]
    version = prior["version"]

    def check_existing(data):
        task = data.get("claim_task")
        if task == "audit":
            return audit(data, disputed)
        if task == "plan":
            return dict(decision="narrow", reason="Limit the claim to matched samples.", gap=None)
        if task == "repair":
            return repair(data, "Matched waits varied in the reported samples.")
        return investigate(data)

    log.update(respond=check_existing, searches=[], reads=[], requests=[])
    reason = "Check what the sources establish."
    for invalid in (0, -1, True, 1.5, "10", 10001):
        with pytest.raises(PaperError):
            session.command(command(previous, "audit", reason, claim_budget=invalid))
    assert not log["requests"]
    launch = command(previous, "audit", reason, claim_budget=1)
    session.command(launch)
    paused = done(session)
    assert paused["phase"] == "evidence", paused["events"][-4:]
    assert paused["claims"]["used"] == paused["claims"]["budget"] == 1
    assert len(log["requests"]) == 1
    assert log["requests"][0]["payload"]["claim_task"] == "audit"
    assert session.file("history.json") == history and session.file("paper.html") == article
    assert session.adaptive_path.read_bytes() == original
    for invalid in (launch, command(paused, "approve", "Override."), command(paused, "resume"),
                    command(paused, "fund", claim_budget=5), command(paused, "fund", reason)):
        with pytest.raises(PaperError):
            session.command(invalid)
    restored = PaperDesk(session.project, archived=True)
    assert restored.snapshot()["phase"] == "evidence" and len(log["requests"]) == 1
    restored.command(command(paused, "fund", "Keep a narrower finding.", claim_budget=20))
    view = done(restored)
    assert view["phase"] == "decision", view["events"][-4:]
    assert not log["searches"] and not log["reads"]
    assert restored.file("history.json") == history
    assert view["drafts"][-1]["version"] == version + 1
    assert len(view["drafts"][-1]["reviews"]) == 3
    assert disputed not in json.dumps(view["drafts"][-1]["claim_rows"])
    restored.command(command(view, "approve", "The revision keeps only the matched samples."))
    exported = restored.file("history.json")
    assert exported != history and b"Unquoted adaptive body" not in exported
    reopened = PaperDesk(session.project, archived=True)
    assert reopened.file(f"v{version}.html") == article
    assert reopened.file("history.json") == exported
    assert reopened.adaptive_path.read_bytes() == original
    assert session.project.store.snapshot() == before and len(log["runs"]) == 2
    # The outer checksum alone cannot authorize swapping the passage behind a claim.
    record = json.loads(reopened.claim_path.read_text(encoding="utf8"))
    for change in ("approval", "allowance", "history"):
        invalid = deepcopy(record["data"])
        if change == "approval":
            invalid["decisions"].pop()
        elif change == "allowance":
            invalid["claims"]["budget"] += 1
        else:
            invalid["claims"]["history"][0]["rows"][0]["text"] += " Changed."
        _atomic(reopened.claim_path, dict(data=invalid, sha256=digest(invalid)))
        with pytest.raises(ValueError):
            PaperDesk(session.project, archived=True).file("history.json")
    rows = record["data"]["drafts"][-1]["claim_rows"]
    link = next(link for row in rows for claim in row["claims"] for link in claim["links"]
                if link["ref"].startswith("L"))
    link["offset"] += 1
    record["sha256"] = digest(record["data"])
    _atomic(reopened.claim_path, record)
    with pytest.raises(ValueError):
        PaperDesk(session.project, archived=True).file("history.json")


def test_first_check_of_pending_revision_keeps_last_approved_download(library, monkeypatch):  # noqa: F811
    session, log, approved = start_from(library, monkeypatch)
    original = session.file("history.json")
    session.command(command(approved, "investigate", reviewers=_CONFIG, budget=30))
    pending = done(session)
    assert pending["phase"] == "decision"
    log["respond"] = audit
    session.command(command(pending, "audit", "Recheck the revision.", claim_budget=1))
    assert done(session)["phase"] == "evidence"
    assert PaperDesk(session.project, archived=True).file("history.json") == original


def test_interrupted_audit_cannot_publish_or_charge_again_until_resumed(desk):  # noqa: F811
    session, log = desk
    entered, release = Event(), Event()

    def pause(data):
        if data.get("claim_task") == "audit":
            entered.set()
            assert release.wait(15)
            return audit(data)
        return answer(data)

    log["respond"] = pause
    session.command(command(session.snapshot(), claim_budget=20))
    try:
        assert entered.wait(15)
        session.close()
    finally:
        release.set()
    restored = PaperDesk(session.project, archived=True)
    view = restored.snapshot()
    assert view["phase"] == "blocked"
    assert view["claims"]["used"] == 1 and len(log["requests"]) == 2
    assert not view["drafts"]
    with pytest.raises(PaperError):
        restored.file("paper.html")
    restored.command(command(view, "resume"))
    final = done(restored)
    assert final["phase"] == "decision", final["events"][-4:]
    assert all(d["claim_rows"] for d in final["drafts"])
    assert log["requests"][2]["payload"]["claim_task"] == "audit"


def test_model_can_pause_with_unspent_points_and_pi_cannot_waive_a_gap(desk):  # noqa: F811
    session, log = desk
    guidance = "Omit the condition that was never measured."

    def consult(data):
        task = data.get("claim_task")
        if task == "audit":
            return audit(data)
        if task == "plan":
            if data["pi_guidance"] == guidance:
                return dict(decision="narrow", reason="Omit the unmeasured condition.", gap=None)
            return dict(decision="pi", reason="The target workload is ambiguous.", gap=None)
        if task == "repair":
            return repair(data, "Only the measured queues are in scope.")
        result = answer(data)
        if "sections" in result:
            result["sections"]["related_work"][0]["text"] += " " + _UNSUPPORTED
        return result

    log["respond"] = consult
    session.command(command(session.snapshot(), claim_budget=25))
    paused = done(session)
    assert paused["phase"] == "evidence", paused["events"][-4:]
    claims = paused["claims"]
    assert claims["used"] < claims["budget"] and claims["stage"] == "plan"
    assert not any(r["role"] == "judge" and "claim_task" not in r["payload"] for r in log["requests"])
    assert not paused["drafts"] and "approve" not in paused["actions"]
    with pytest.raises(PaperError):
        session.command(command(paused, "approve", "Override."))
    session.command(command(paused, "fund", guidance, claim_budget=5))
    view = done(session)
    assert view["phase"] == "decision", view["events"][-4:]
    assert _UNSUPPORTED in json.dumps(view["claims"]["history"])
    assert _UNSUPPORTED not in json.dumps(view["drafts"][0]["claim_rows"])
