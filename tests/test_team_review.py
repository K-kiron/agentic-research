"""Exercise independent proposal provenance, ballot isolation and disagreement handling."""

import pytest

from agentic_research.llm import ChatDriver
from agentic_research.team_review import ballot, judge_packets, pool, tally, validate_proposal


def card(question, **changes):
    source = dict(id="local", question=question, importance="selection", gap="unclear effect",
                  mechanism="anchoring", alternative="length", test="matched comparison",
                  consequence="reconsider shuffling", feasibility="one week",
                  source_ids=["private_ref"], quote="rank effects")
    return {**source, **changes}


def test_independent_proposal_requires_one_complete_source_bound_card():
    sources = {"private_ref": {"text": "We found rank effects."}, "other": {"text": "Another finding."}}
    author = card("Does order matter?")
    assert validate_proposal({"cards": [author]}, sources) == author
    for malformed in ([], [author, dict(author, id="two")], [dict(author, member_id="forged")],
                      [dict(author, source_ids=["other", "private_ref"])], [dict(author, quote="imagined")],
                      [dict(author, source_ids=["missing"])], [dict(author, test=" ")]):
        with pytest.raises(ValueError):
            validate_proposal({"cards": malformed}, sources)


def test_indexed_chat_keeps_the_independent_author_contract_and_expands_the_cited_excerpt():
    strategy = dict(focus="rigor", guidance="Control for length.")
    sources = {"other": {"text": "Different paper."}, "private_ref": {"text": "We found rank effects."}}
    payload = dict(independent_proposal=True, research_strategy=strategy, sources=sources)
    _, request, excerpts = ChatDriver.prepare("agenda", payload)
    assert request["payload"]["research_strategy"] == strategy
    assert "one falsifiable research question" in request["payload"]["instructions"]
    draft = card("Does order matter?", quote="@2.1")
    del draft["source_ids"]
    answer = ChatDriver.normalize("agenda", {"cards": [draft]}, excerpts)
    proposal = validate_proposal(answer, sources)
    assert proposal["source_ids"] == ["private_ref"]
    assert proposal["quote"] == "We found rank effects."


@pytest.mark.parametrize("first, second", [
    ("Does the order matter?", "Research question: DOES   order matter"),
    ("顺序改变结果吗？", "研究问题：顺序 改变结果吗。"),
    ("Does café A win?", "Does cafe\u0301 A win？"),
])
def test_pool_groups_typographic_variants_and_retains_provenance(first, second):
    entries = [("m1", card(first)), ("m2", card(second)), ("m3", card("Can longer prompts help?"))]
    cards, candidates = pool(entries)
    assert cards == [card(first, id="RQ1"), card("Can longer prompts help?", id="RQ2")]
    assert [c["member_id"] for c in candidates] == ["m1", "m2", "m3"]
    assert [c["rq_id"] for c in candidates] == ["RQ1", "RQ1", "RQ2"]
    assert [c["duplicate"] for c in candidates] == [False, True, False]
    assert candidates[1]["reason"] and candidates[1]["card"] == entries[1][1]
    cards[0]["source_ids"].clear()
    entries[1][1]["question"] = "edited"
    assert candidates[0]["card"] == card(first)
    assert candidates[1]["card"] == card(second)


@pytest.mark.parametrize("other", [
    card("Does shuffling not help at n > 20?"),
    card("Does shuffling help at n < 20?"),
    card("Does shuffling help at n > 2?"),
    card("Does shuffling help at n > 20?", mechanism="primacy"),
    card("Does shuffling help at n > 20?", test="different intervention"),
])
def test_pool_keeps_opposite_hypotheses_and_distinct_designs(other):
    cards, _ = pool([("m1", card("Does shuffling help at n > 20?")), ("m2", other)])
    assert len(cards) == 2


def test_pool_preserves_negation_in_chinese():
    cards, _ = pool([("m1", card("顺序改变结果吗？")), ("m2", card("顺序不改变结果吗？"))])
    assert len(cards) == 2


@pytest.mark.parametrize("questions, judges", [(1, 3), (2, 5), (4, 4), (6, 5)])
def test_rotation_balances_positions_without_revealing_authorship(questions, judges):
    cards = [card(f"Question {i}?", id=f"RQ{i}", member_id="private_author",
                  votes="private_vote", profile="private_model") for i in range(questions)]
    panels = list(judge_packets(cards, judges, seed=13))
    assert panels == list(judge_packets(cards, judges, seed=13))
    assert len(panels) == judges
    for packet, mapping in panels:
        assert "private_" not in str(packet)
        assert set(mapping) == set(packet["cards"])
        assert all("id" not in c and "source_ids" not in c for c in packet["cards"].values())
        for label, rq_id in mapping.items():
            assert packet["cards"][label]["question"] == f"Question {rq_id[2:]}?"
    for letter in panels[0][1]:
        seen = [mapping[letter] for _, mapping in panels]
        assert len(set(seen)) == min(questions, judges)
    panels[0][0]["cards"]["A"]["question"] = "leaked"
    assert "leaked" not in str(cards) and "leaked" not in str(panels[1:])


def vote(ranking="AB", fund="A", novelty=3):
    return dict(ranking=list(ranking), fund=list(fund), objection="Order effect", test="Counterbalance",
                scores={k: dict(novelty=novelty, rigor=3, feasibility=4) for k in ranking})


def test_translate_and_validate_all_criteria_and_labels():
    mapping = {"A": "RQ2", "B": "RQ1"}
    raw = vote()
    raw["scores"]["A"]["rigor"] = 2
    actual = ballot(raw, mapping)
    assert actual["scores"]["RQ2"]["rigor"] == 2
    assert actual["ranking"] == ["RQ2", "RQ1"] and actual["fund"] == ["RQ2"]
    assert actual["objection"] == raw["objection"] and actual["test"] == raw["test"]
    for malformed in (vote("A"), vote("AA"), vote(fund="CC"), vote(fund="C"), vote(fund="AA"),
                      dict(raw, objection=""), dict(raw, member_id="forged"), dict(raw, scores={}),
                      dict(raw, scores={"A": {"novelty": 4}, "B": raw["scores"]["B"]}),
                      *(vote(novelty=n) for n in (True, 0, 6, 2.5, "5", None))):
        with pytest.raises(ValueError):
            ballot(malformed, mapping)


def test_majority_does_not_hide_a_minority_route_or_score_disagreement():
    mapping = {"A": "RQ1", "B": "RQ2"}
    ballots = [ballot(v, mapping) for v in [vote(novelty=1), vote(), vote("BA", "B", novelty=5)]]
    result = tally([{"id": k} for k in mapping.values()], ballots)
    assert result["selected"] == "RQ1"
    assert [r["votes"] for r in result["scores"]] == [2, 1]
    assert result["scores"][0]["novelty"] == 3
    assert result["scores"][1]["ranks"] == [2, 2, 1]
    assert [c["rq_id"] for c in result["conflicts"] if c["minority"]] == ["RQ2"]
    assert "创新性" in result["conflicts"][1]["reason"]


def test_majority_threshold_tied_winners_and_distinct_judge_ids():
    cards = [{"id": "A"}, {"id": "B"}]
    assert tally(cards, [vote(), vote(), vote("BA", "B"), vote("BA", "B")])["selected"] is None
    tied = tally(cards, [vote(fund="AB"), vote(fund="AB"), vote("BA", "AB"), vote("BA", "AB")])
    assert tied["selected"] is None
    assert len(tied["conflicts"]) == 2
    assert all("并列" in c["reason"] and not c["minority"] for c in tied["conflicts"])
    assert tally(cards, [vote(), vote(), vote(), vote("BA", "B"), vote("BA", "B")])["selected"] == "A"
    with pytest.raises(ValueError, match="per judge"):
        tally(cards, [dict(vote(), member_id=judge) for judge in ("j1", "j2", "j1")])


def test_single_remaining_candidate_still_needs_support_and_dissent_is_visible():
    cards = [{"id": "A"}]
    assert tally(cards, [vote("A", "") for _ in range(3)])["selected"] is None
    result = tally(cards, [vote("A", novelty=n) for n in (5, 5, 1)])
    assert result["selected"] == "A"
    assert "创新性" in result["conflicts"][0]["reason"]
    assert not result["conflicts"][0]["minority"]
