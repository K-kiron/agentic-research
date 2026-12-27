"""Reviewer decisions depend only on that seat's accumulated, verified evidence."""

from copy import deepcopy
import json

import pytest

from agentic_research import adaptive_search as search
from agentic_research import paper_reading as reading
from test_paper_reading import A, B, C, D, GAP, article, assessment, metadata, note


TARGETS = [dict(id="C1", section="discussion", text="The groups were matched.", refs=["L1A"], priority=True),
           dict(id="C2", section="conclusion", text="The contrast was positive.", refs=[], priority=False)]


def step(t):
    return search.next_step(t, TARGETS, 6+len(t["rounds"]))


def apply(t, **answer):
    search.apply(t, TARGETS, 6+len(t["rounds"]), step(t), answer)


def plan(t, query=None, *, decision="search", target="C1", checks=()):
    gap = dict(GAP, queries=[query]) if decision == "search" else None
    apply(t, decision=decision, target=target, reason="Check matched controls.", gap=gap, checks=list(checks))


def check(claim, ref, verdict="supports"):
    return dict(claim=claim, verdict=verdict, refs=[ref], reason="Matched treatment and control arms.")


def results(t, result):
    apply(t, accessed="2026-01-05", result=result)


def read(t, pid, relation="supports"):
    apply(t, ids=[pid], reason="A matched design.")
    results(t, article(pid))
    apply(t, notes=[note()])
    apply(t, notes=[note()])
    key = t["rounds"][-1]["papers"][0]["source_id"]
    report = assessment(key)
    report["comparisons"][0]["relation"] = relation
    apply(t, **report)


def test_replanning_follows_targets_and_can_exceed_old_allowance():
    t = search.new(1)
    t.update(prior_queries=["author names"], attempted_ids=[D])
    p = step(t)["payload"]
    assert p["reading_task"] == "adapt" and p["uncovered"] == ["C1", "C2"]
    assert p["targets"] == TARGETS and "counterevidence" in p["instructions"]
    p["targets"][0]["text"] = "modified"
    assert step(t)["payload"]["targets"] == TARGETS
    checks = [check("C1", "L6A")]
    for i, (pid, query) in enumerate(((A, "matched controls"), (B, "failed replication"), (C, "paired bias"))):
        plan(t, query, checks=checks if i else [], target="C2" if i else "C1")
        results(t, [metadata(x) for x in (D, A, B, C)])
        candidates = step(t)["payload"]["candidates"]
        assert [item["id"] for item in candidates] == [A, B, C][i:]
        read(t, pid)
        t = json.loads(json.dumps(t))
        payload = step(t)["payload"]
        assert payload["reading_task"] == "adapt" and len(payload["history"]) == i+1
        assert "abstract" not in json.dumps(payload["history"])
        assert len(search.sources(t)) == i+1
    assert step(t)["payload"]["uncovered"] == ["C2"]
    plan(t, decision="sufficient", checks=[*checks, check("C2", "L8A")])
    assert t["status"] == "sufficient" and step(t) is None
    assert [r["target"] for r in t["rounds"]] == ["C1", "C2", "C2"]


def test_an_empty_search_changes_strategy_and_repeated_work_goes_to_pi():
    t = search.new(2)
    plan(t, "matched failures")
    results(t, [])
    assert "matched failures" in json.dumps(step(t)["payload"]["history"])
    plan(t, "alternative assignments")
    results(t, [metadata(A)])
    apply(t, ids=[], reason="Only a simulation.")
    plan(t, "Assignments  ALTERNATIVE")
    assert t["status"] == "needs_pi" and t["reason"] and step(t) is None
    search.restart(t, "Look at negative controls.")
    assert len(t["rounds"]) == 2 and "negative controls" in step(t)["payload"]["guidance"]
    plan(t, "negative controls")
    assert step(t)["payload"]["query"] == "negative controls"
    results(t, [metadata(B)])
    read(t, B)
    plan(t, decision="sufficient", checks=[check("C1", "L8A")])
    assert t["status"] == "needs_pi" and "C2" in t["reason"]


def test_no_new_candidates_stop_a_stall_without_buying_a_second_read():
    t = search.new(2)
    plan(t, "matched failures")
    results(t, [metadata(A)])
    read(t, A)
    plan(t, "loss negative controls")
    results(t, [metadata(A)])
    assert t["status"] == "needs_pi" and step(t) is None and len(search.sources(t)) == 1


def test_repeated_empty_results_with_the_same_strategy_need_a_pi():
    t = search.new(2)
    for query in ("causal controls", "matched counterexamples"):
        plan(t, query)
        results(t, [])
    assert t["status"] == "needs_pi" and not t["checks"]
    search.restart(t, "Try a different paper title.")
    plan(t, "author study")
    results(t, [])
    assert t["status"] == "active"


def test_mixed_duplicate_search_runs_only_the_fresh_keywords():
    t = search.new(2)
    t["prior_queries"] = ["matched failures"]
    apply(t, decision="search", target="C1", reason="Try the paper title.",
          gap=dict(GAP, queries=["failures MATCHED", "trial design"]), checks=[])
    assert step(t)["payload"] == dict(query="trial design")
    results(t, [metadata(A)])
    assert step(t)["payload"]["reading_task"] == "select"


def test_partial_or_failed_articles_cannot_cover_a_claim():
    t = search.new(3)
    plan(t, "matched failures")
    results(t, [metadata(A), metadata(B)])
    apply(t, ids=[A, B], reason="Potentially relevant.")
    results(t, article(A, complete=False))
    apply(t, accessed="2026-01-01", error="Unavailable")
    assert not search.sources(t)
    with pytest.raises(ValueError):
        plan(t, decision="sufficient", checks=[check("C1", "L6B")])
    plan(t, decision="pi")
    assert t["status"] == "needs_pi"


def test_conflict_escalates_even_if_reviewer_attempts_to_continue():
    t = search.new(1)
    plan(t, "contrary results")
    results(t, [metadata(A)])
    read(t, A, "contradicts")
    contradiction = check("C1", "L6A", "contradicts")
    plan(t, "more evidence", checks=[contradiction])
    assert t["status"] == "needs_pi" and t["checks"] == [contradiction] and step(t) is None
    search.restart(t, "Find alternative explanations for the contradiction.")
    plan(t, "confounding bias", checks=[contradiction])
    assert step(t)["kind"] == "search"
    results(t, [metadata(B)])
    read(t, B)
    before = deepcopy(t)
    with pytest.raises(ValueError):
        plan(t, decision="sufficient", checks=[check("C1", "L7A"), check("C2", "L7A")])
    assert t == before
    plan(t, decision="sufficient", checks=[contradiction, check("C2", "L7A")])
    assert t["status"] == "needs_pi" and t["checks"][0] == contradiction


def test_restart_at_incomplete_article_does_not_replay_selection_or_reading():
    t = search.new(1)
    plan(t, "control mechanisms")
    results(t, [metadata(A)])
    apply(t, ids=[A], reason="Matched conditions.")
    results(t, article(A))
    apply(t, notes=[note()])
    t.update(status="needs_pi", reason="Budget")
    assert step(t) is None
    search.restart(t, "Complete the full text.")
    assert step(t)["payload"]["chunk"] == 2
    apply(t, notes=[note()])
    apply(t, **assessment("L6A"))
    plan(t, "additional design", checks=[check("C1", "L6A", "contradicts")])
    assert t["status"] == "needs_pi"


@pytest.mark.parametrize("bad", ["https://example.org", "sk-12345678 secret", "one", "a b and d", None])
def test_no_untrusted_search_can_reach_the_network(bad):
    t = search.new(1)
    with pytest.raises(ValueError):
        plan(t, bad)
    assert t == search.new(1)


def test_reject_cross_seat_stale_or_unverified_answers_atomically():
    a, b = search.new(1), search.new(2)
    first = step(a)
    plan(a, "unmatched study")
    before = deepcopy(a)
    with pytest.raises(ValueError):
        search.apply(a, TARGETS, 7, first, GAP)
    assert a == before and "unmatched study" not in json.dumps(step(b))
    plan(b, "unmatched study")
    with pytest.raises(ValueError):
        search.apply(b, TARGETS, 7, step(a), dict(accessed="2026-01-01", result=[metadata(A)]))
    results(a, [metadata(A)])
    read(a, A, "background")
    before = deepcopy(a)
    for candidate in [check("C1", "L7A"), check("C1", "L6A"), check("C100", "L6A")]:
        with pytest.raises(ValueError):
            plan(a, "different controls", checks=[candidate])
        assert a == before
    a["rounds"][0]["papers"][0]["notes"][0]["offset"] += 1
    with pytest.raises(ValueError):
        search.sources(a)


@pytest.fixture
def archived():
    old = search.new(1)
    plan(old, "matched failures")
    results(old, [metadata(A)])
    read(old, A)
    p = old["rounds"][0]["papers"][0]
    p["notes"][0]["finding"] = "Private prior observation."
    return {"L1A": dict(p, source_id="L1A")}


DISPUTED = [dict(TARGETS[0], disputed=["L1A"]), TARGETS[1]]


def reread(t, archive, **values):
    answer = dict(decision="reread", target="C1", reason="Check the quoted treatment.",
                  gap=None, ref="L1A", checks=[])
    answer.update(values)
    number = 6 + len(t["rounds"])
    action = search.next_step(t, DISPUTED, number)
    search.apply(t, DISPUTED, number, action, answer, archive=archive)


def test_disputed_article_is_independently_reread_and_linked_to_the_correct_paragraph(archived):
    t = dict(search.new(2), disputed_ids={"L1A": A})
    before = deepcopy(archived)
    assert search.unresolved(t, DISPUTED) == ["C1"]
    assert search.next_step(t, DISPUTED, 6)["payload"]["rereadable"] == ["L1A"]
    reread(t, archived)
    row = t["rounds"][0]
    assert row["ref"] == "L1A" and not row["searches"] and row["gap"]["queries"] == []
    assert "Private prior" not in json.dumps(t)
    assert row["papers"][0]["sha256"] == archived["L1A"]["sha256"] and not row["papers"][0]["notes"]
    for i in (1, 2):
        assert step(t)["payload"]["reading_task"] == "read" and step(t)["payload"]["chunk"] == i
        apply(t, notes=[note("s3")])
    review = assessment("L6A")
    review["comparisons"][0]["relation"] = "qualifies"
    apply(t, **review)
    assert archived == before and search.sources(t)[0]["paper_id"] == A
    assert "text" not in reading.public(row)["papers"][0] and not step(t)["payload"]["rereadable"]
    with pytest.raises(ValueError):
        reread(t, archived)

    # Another search may supply relevant context but cannot replace a direct citation check.
    plan(t, "matched treatment")
    results(t, [metadata(A), metadata(B)])
    assert [p["id"] for p in step(t)["payload"]["candidates"]] == [B]
    read(t, B)
    for direct in (False, True):
        trial = deepcopy(t)
        checks = [check("C1", "L6A" if direct else "L7A"), check("C2", "L6A")]
        search.apply(trial, DISPUTED, 8, search.next_step(trial, DISPUTED, 8),
                     dict(decision="sufficient", target="C1", reason="Matched.", gap=None, checks=checks))
        assert search.unresolved(trial, DISPUTED) == ([] if direct else ["C1"])
        assert trial["status"] == ("sufficient" if direct else "needs_pi")


def test_reread_rejects_forged_or_unassigned_articles_without_changing_state(archived):
    t = dict(search.new(3), disputed_ids={"L1A": A})
    before = deepcopy(t)
    for key, value in [("status", "partial"), ("source_id", "L1B"), ("sha256", "edited"),
                       ("id", D), ("url", article(C)["url"]), ("processed", 0)]:
        with pytest.raises(ValueError):
            reread(t, {"L1A": dict(archived["L1A"], **{key: value})})
    for invalid in (dict(target="C2"), dict(ref="L3A"), dict(ref="S1"), dict(gap=GAP)):
        with pytest.raises(ValueError):
            reread(t, archived, **invalid)
    assert t == before


def test_same_id_different_body_cannot_clear_a_dispute_or_block_the_original(archived):
    t = dict(search.new(2), disputed_ids={"L1A": A}, disputed_hashes={"L1A": archived["L1A"]["sha256"]})
    plan(t, "direct provenance")
    results(t, [metadata(A)])
    apply(t, ids=[A], reason="Potentially a revision.")
    results(t, dict(article(A), text=article(A)["text"]+"A different version."))
    apply(t, notes=[note()])
    apply(t, notes=[note()])
    review = assessment("L6A")
    review["comparisons"][0]["relation"] = "supports"
    apply(t, **review)
    comparisons = [check("C1", "L6A"), check("C2", "L6A")]
    payload = search.next_step(t, DISPUTED, 7)["payload"]
    assert payload["rereadable"] == ["L1A"] and "disputed_passages" in payload["instructions"]
    search.apply(t, DISPUTED, 7, search.next_step(t, DISPUTED, 7),
                 dict(decision="sufficient", target="C1", reason="Matched.", gap=None, checks=comparisons))
    assert t["status"] == "needs_pi" and search.unresolved(t, DISPUTED) == ["C1"]
    search.restart(t, "Inspect the original version.")
    with pytest.raises(ValueError):
        reread(dict(t, disputed_hashes={"L1A": "other digest"}), archived)
    reread(t, archived, checks=comparisons)
    assert step(t)["kind"] == "model" and t["rounds"][-1]["ref"] == "L1A"
