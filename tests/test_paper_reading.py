"""Offline checks for article coverage, recovery and attribution during revision."""

from copy import deepcopy
from hashlib import sha256
import json

import pytest

from agentic_research import paper_reading as reading, paper_sources

A, B, C, D = "2301.12345", "2402.12345", "2503.12345", "2512.00001"
GAP = dict(question="Does the earlier work include a paired control?", queries=["paired controls"])
CONTEXT = dict(sources=[dict(paper_id=C)], attempted_ids=[D])
PASSAGE = "Matched records were evaluated under two conditions. "


def metadata(pid):
    return dict(id=pid, title=f"Study {pid}", url=f"https://arxiv.org/abs/{pid}v2",
                abstract="An abstract alone is insufficient.")


def article(pid, complete=True):
    # The leading whitespace on interior spans tests exact offsets after stripping.
    return dict(url=f"https://arxiv.org/html/{pid}v2", text=PASSAGE * 500,
                complete=complete, format="html", references=[])


def note(span="s2"):
    return dict(span=span, finding="Paired records", limitation="One sample")


def comparison(key):
    return dict(id=key, comparison="Both studies matched records, but their sampling frames differ.",
                relation="contradicts", limitation="The earlier study tested a different outcome.")


def assessment(*keys):
    return dict(closest=keys[0], comparisons=list(map(comparison, keys)),
                novelty="The comparison covers a different outcome.", unresolved="Small search scope.")


def network(row):
    step = reading.next_step(row, CONTEXT)
    reading.apply(row, step, reading.perform(step))


def answer(row, **response):
    reading.apply(row, reading.next_step(row, CONTEXT), response)


@pytest.fixture
def selected(monkeypatch):
    row = reading.new_round(GAP, "writer", 1)
    monkeypatch.setattr(paper_sources, "search", lambda query, limit: [metadata(A), metadata(B)])
    monkeypatch.setattr(paper_sources, "read", lambda paper: article(paper["id"]))
    network(row)
    answer(row, reason="Relevant paired study", ids=[A])
    return row


def test_coverage_across_resume_and_contrary_findings(monkeypatch):
    row = reading.new_round(dict(GAP, queries=["paired controls", "replication failure"]), "v3-r1", 2)
    calls = []
    results = [[metadata(C), metadata(A)], [metadata(A), metadata(D), metadata(B)]]

    def search(query, limit):
        calls.append(query)
        return results.pop(0)

    def read(paper):
        calls.append(paper["id"])
        return article(paper["id"], complete=paper["id"] != A)

    monkeypatch.setattr(paper_sources, "search", search)
    monkeypatch.setattr(paper_sources, "read", read)
    assert reading.public(row)["searches"] == []
    network(row)
    network(row)
    step = reading.next_step(row, CONTEXT)
    assert [c["id"] for c in step["payload"]["candidates"]] == [A, B]
    answer(row, reason="Primary and competing method.", ids=[A, B])
    network(row)
    network(row)
    assert row["papers"][0]["status"] == "partial"
    assert calls == ["paired controls", "replication failure", A, B]
    for i in (1, 2):
        # Simulate a process restart for every chunk.
        row = json.loads(json.dumps(row))
        step = reading.next_step(row, CONTEXT)
        assert step["payload"]["chunk"] == i and step["payload"]["id"] == B
        assert row["papers"][1]["processed"] == i-1
        answer(row, notes=[note()])
        assert not reading.output(row)
    compare = reading.next_step(row, CONTEXT)["payload"]
    assert compare["reading_task"] == "compare"
    assert [p["source_id"] for p in compare["papers"]] == ["L2B"]
    first = compare["papers"][0]["context"][0]
    selected = row["papers"][1]["notes"][0]
    assert first["start"] == max(0, selected["offset"] - 220)
    end = selected["offset"] + len(selected["quote"]) + 220
    assert first["text"] == article(B)["text"][first["start"]:end]
    answer(row, **assessment("L2B"))
    assert reading.next_step(row, CONTEXT) is None
    view = reading.public(row)
    assert view["assessment"]["closest"] == "L2B"
    assert view["papers"][1]["processed"] == view["papers"][1]["chunks"] == 2
    source, = reading.output(row)
    assert source["relation"] == "contradicts" and source["paper_id"] == B
    text = article(B)["text"]
    assert source["sha256"] == sha256(text.encode()).hexdigest()
    assert "text" not in view["papers"][1] and "abstract" not in json.dumps(view)
    assert [n["quote"] for n in view["papers"][1]["notes"]] == source["excerpt"].splitlines()
    assert source["offsets"] == [n["offset"] for n in view["papers"][1]["notes"]]
    for n in view["papers"][1]["notes"]:
        assert n["quote"] == text[n["offset"]:n["offset"] + len(n["quote"])]


def test_reject_bad_selection_and_no_unrelated_article(monkeypatch):
    row = reading.new_round(GAP, "author", 1)
    monkeypatch.setattr(paper_sources, "search", lambda *_: [metadata(A), metadata(B), metadata(C)])
    network(row)
    before = deepcopy(row)
    for ids in ([D], [C], [A, B, D], [A, A], None):
        with pytest.raises(ValueError):
            answer(row, ids=ids, reason="Irrelevant")
        assert row == before
    answer(row, ids=[], reason="No relevant work.")
    assert not reading.output(row) and row["assessment"]["unresolved"]


def test_response_rejection_is_atomic_and_stale_chunk_cannot_advance(selected):
    row = selected
    network(row)
    step = reading.next_step(row, CONTEXT)
    before = deepcopy(row)
    for invalid in ([note(), note("s99999")], [note(), note()], [dict(note(), quote="forged")], None):
        with pytest.raises(ValueError):
            answer(row, notes=invalid)
        assert row == before
    answer(row, notes=[note()])
    with pytest.raises(ValueError):
        reading.apply(row, step, dict(notes=[]))
    answer(row, notes=[])
    assert row["phase"] == "compare"
    for invalid in (assessment("L1B"), assessment("L1A", "L1A"), dict(assessment("L1A"), comparisons=[]),
                    dict(assessment("L1A"), novelty="This is the first study.")):
        with pytest.raises(ValueError):
            answer(row, **invalid)
        assert row["comparisons"] == [] and not reading.output(row)
    answer(row, **assessment("L1A"))
    for field, value in (("url", article(B)["url"]), ("text", "edited"), ("processed", 1),
                         ("sha256", "changed"), ("status", "partial"), ("title", "another article")):
        copy = deepcopy(row)
        copy["papers"][0][field] = value
        with pytest.raises(ValueError):
            reading.output(copy)
    for field, value in (("offset", 0), ("quote", "invented"), ("span", "s999")):
        copy = deepcopy(row)
        copy["papers"][0]["notes"][0][field] = value
        with pytest.raises(ValueError):
            reading.public(copy)


@pytest.mark.parametrize("query", ["", "https://example.org", "name@example.org", "Bearer secret",
                                   "secret query", "sk-12345678 private", "x " + "a" * 48, "single",
                                   "one two three four five six seven eight nine"])
def test_reject_unsafe_keywords(query):
    with pytest.raises(ValueError):
        reading.new_round(dict(GAP, queries=[query]), "author", 1)


@pytest.mark.parametrize("failure", ["search", "fetch", "partial", "empty_notes"])
def test_no_usable_evidence_is_visible_and_never_becomes_a_source(monkeypatch, failure):
    row = reading.new_round(GAP, "author", 1)

    def unavailable(*_):
        raise ValueError("private transport trace")

    monkeypatch.setattr(paper_sources, "search", unavailable if failure == "search" else lambda *_: [metadata(A)])
    monkeypatch.setattr(paper_sources, "read", unavailable if failure == "fetch" else
                        lambda paper: article(A, complete=failure != "partial"))
    network(row)
    if row["phase"] == "select":
        answer(row, ids=[A], reason="Relevant study")
        network(row)
        while row["phase"] == "read":
            answer(row, notes=[])
    view = reading.public(row)
    assert reading.next_step(row, CONTEXT) is None and not view["sources"]
    assert view["assessment"]["unresolved"] and "private" not in json.dumps(view)
