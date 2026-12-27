"""Independent reviewer trails use only local responses in these tests."""

from copy import deepcopy
import json

import pytest

from agentic_research import reviewer_search as search
from test_paper_reading import A, B, C, GAP, article, assessment, metadata, note


def advance(trail, **answer):
    search.apply(trail, search.next_step(trail), answer)


def results(trail, result):
    advance(trail, accessed="2026-01-01", result=result)


def test_each_step_and_public_view_are_detached_from_the_checkpoint():
    for seat in (0, 4, True, "1"):
        with pytest.raises(ValueError):
            search.new(seat)
    trail = search.new(1)
    advance(trail, **GAP)
    results(trail, [metadata(A)])
    advance(trail, reason="Relevant sample.", ids=[A])
    step = search.next_step(trail)
    before = deepcopy(trail)
    step["payload"]["paper"]["id"] = C
    with pytest.raises(ValueError):
        search.apply(trail, step, dict(accessed="2026-01-01", result=article(C)))
    search.public(trail)["row"]["gap"]["queries"].append("other query")
    assert trail == before


def test_isolated_plans_and_candidate_pools_reject_foreign_or_stale_responses():
    a, b = search.new(1), search.new(2)
    assert search.public(a) == dict(seat=1, phase="plan", row=None)
    plan = search.next_step(a)
    assert plan["payload"]["reading_task"] == "plan"
    assert "counterevidence" in plan["payload"]["instructions"]
    with pytest.raises(ValueError):
        search.apply(b, plan, GAP)
    advance(a, **GAP)
    with pytest.raises(ValueError):
        search.apply(a, plan, GAP)
    advance(b, question="What qualifies the observed contrast?", queries=["paired outcomes"])
    results(a, [metadata(A), metadata(B)])
    results(b, [metadata(B), metadata(C)])
    assert [p["id"] for p in search.next_step(b)["payload"]["candidates"]] == [B, C]
    assert A not in json.dumps(search.next_step(b))
    before = deepcopy(b)
    with pytest.raises(ValueError):
        advance(b, reason="Not found in my results.", ids=[A])
    with pytest.raises(ValueError):
        search.apply(b, search.next_step(a), dict(reason="Shared paper.", ids=[B]))
    assert b == before
    advance(a, reason="Primary study.", ids=[B])
    advance(b, reason="Different interpretation.", ids=[B])
    assert search.next_step(a)["payload"] == search.next_step(b)["payload"]
    assert search.next_step(a)["seat"] != search.next_step(b)["seat"]
    with pytest.raises(ValueError):
        search.public(dict(a, row=b["row"]))
    with pytest.raises(ValueError):
        search.coverage([a, a])


@pytest.mark.parametrize("bad", [None, dict(GAP, queries=["private URL https://x.example"]),
                                 dict(GAP, queries=["sk-12345678 secret"]), dict(GAP, queries=[]),
                                 dict(GAP, queries=["paired controls", "Paired  Controls"]),
                                 dict(GAP, queries=["paired controls", "other control", "control study"])])
def test_untrusted_plan_cannot_start_retrieval(bad):
    trail = search.new(1)
    with pytest.raises(ValueError):
        search.apply(trail, search.next_step(trail), bad)
    assert trail == search.new(1)


def test_resume_after_interruption_validate_all_chunks_and_seal_offsets():
    trail = search.new(3)
    advance(trail, **GAP)
    results(trail, [metadata(B)])
    advance(trail, ids=[B], reason="Matched controls.")
    results(trail, article(B))
    first = search.next_step(trail)
    assert first["payload"]["chunk"] == 1
    before = deepcopy(trail)
    with pytest.raises(ValueError):
        advance(trail, notes=[note(), note("s999999")])
    assert trail == before
    advance(trail, notes=[note()])
    trail = json.loads(json.dumps(trail))
    assert search.next_step(trail)["payload"]["chunk"] == 2
    with pytest.raises(ValueError):
        search.apply(trail, first, dict(notes=[]))
    advance(trail, notes=[note()])
    assert search.coverage([trail])["read"] == 1 and not search.coverage([trail])["verified"]
    with pytest.raises(ValueError):
        advance(trail, **assessment("L3A"))
    advance(trail, **assessment("L5A"))
    assert search.next_step(trail) is None
    view = search.public(trail)
    assert view["row"]["sources"][0]["relation"] == "contradicts"
    assert "text" not in view["row"]["papers"][0] and "abstract" not in json.dumps(view)
    trail["row"]["papers"][0]["notes"][1]["offset"] += 1
    with pytest.raises(ValueError):
        search.coverage([trail])


def test_distinct_evidence_counts_are_by_article_not_mentions_or_reviewers():
    a, b, c = (search.new(i) for i in (1, 2, 3))
    for trail, chosen in [(a, [A, B]), (b, [B, C])]:
        advance(trail, question=GAP["question"], queries=["paired controls", "paired outcomes"])
        results(trail, [metadata(A), metadata(B)])
        results(trail, [metadata(B), metadata(C)])
        advance(trail, reason="Relevant comparison.", ids=chosen)
        for pid in chosen:
            results(trail, article(pid))
            advance(trail, notes=[note()])
            advance(trail, notes=[note()])
    report = assessment("L3A", "L3B")
    report["comparisons"][0]["relation"] = "qualifies"
    advance(a, **report)
    advance(b, **assessment("L4A", "L4B"))
    assert search.coverage([a, b, c])["gaps"] == 0  # A pending plan is not a completed gap.
    advance(c, **GAP)
    advance(c, accessed="2026-01-01", error="Unavailable")
    counts = search.coverage([a, b, c])
    assert counts["searches"] == 5 and counts["candidates"] == 3 and counts["search_errors"] == 1
    assert counts["verified"] == counts["read"] == 3
    assert counts["exclusive"] == 2 and counts["overlap"] == 1 and counts["shared_ids"] == [B]
    assert counts["contradicts"] == 2 and counts["qualifies"] == 1 and counts["gaps"] == 1
    assert [r["exclusive"] for r in counts["reviewers"]] == [1, 1, 0]
    assert [r["gap"] for r in counts["reviewers"]] == [False, False, True]
    assert json.loads(json.dumps(counts)) == counts


def test_inaccessible_empty_and_background_papers_leave_an_explicit_gap():
    failed, empty, background = (search.new(i) for i in (1, 2, 3))
    for trail in (failed, empty, background):
        advance(trail, **GAP)
        results(trail, [metadata(A), metadata(B)])
        advance(trail, reason="Check primary evidence.", ids=[A, B] if trail is failed else [B])
    advance(failed, accessed="2026-01-01", error="Unavailable")
    results(failed, article(B, complete=False))
    for trail in (empty, background):
        results(trail, article(B))
        advance(trail, notes=[] if trail is empty else [note()])
        advance(trail, notes=[])
    report = assessment("L5A")
    report["comparisons"][0]["relation"] = "background"
    advance(background, **report)
    counts = search.coverage([failed, empty, background])
    assert counts["gaps"] == 3 and counts["failed"] == counts["partial"] == 1
    assert counts["read"] == counts["verified"] == 1
    assert counts["overlap"] == counts["contradicts"] == counts["qualifies"] == 0
