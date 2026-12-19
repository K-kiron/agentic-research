"""Paired synthetic fixtures with analytically known outcomes. No API or dataset access."""

import json
from copy import deepcopy

import pytest

from agentic_research.taste_stats import analyze, render_summary


def _row(domain=0, seed=0):
    levels = [1, 2, 2, 3, 5, 4]
    return {
        "id": f"{domain}-{seed}", "domain": str(domain),
        "choices": dict(A=0, B=3, C=1, D=4, E=5),
        "proposals": [{"protocol_id": p} for p in "abcade"],
        "reviews": [{"model": model, "scores": [[x] * 5 for x in levels]}
                    for model in ("m1", "m1", "m2", "m2")],
        "final": {"metric": "balanced accuracy", "baseline": .30,
                  "scores": dict(a=.1, b=.3, c=.3, d=.45, e=.31, f=.5)},
        "pilot": {"scores": dict(d=.1, e=.8)},
    }


def test_exact_sign_flip_uses_domains_instead_of_repeated_tasks():
    rows = [_row(domain, seed) for domain in range(6) for seed in range(2)]
    old = deepcopy(rows)
    stats = analyze(rows)
    assert old == rows
    assert analyze(rows[::-1]) == stats
    assert json.loads(json.dumps(stats, allow_nan=False)) == stats
    diffs = stats["contrasts"]
    assert diffs["D-A"]["blind"] == {
        "mean": 4, "wins": 12, "losses": 0, "ties": 0, "ci95": [4, 4], "sign_flip_p": 2 / 64,
    }
    assert diffs["generation"]["blind"]["mean"] == 2.5
    assert diffs["selection"]["blind"]["mean"] == 1.5
    assert diffs["interaction"]["blind"]["mean"] == 1
    assert diffs["pool"]["blind"]["mean"] == pytest.approx(4 - 5 / 3)
    assert diffs["E-D"]["blind"]["mean"] == -1
    assert diffs["E-D"]["delta_pp"]["mean"] == pytest.approx(-14)
    assert stats["domains"]["0"]["arms"]["D"]["delta_pp"] == pytest.approx(15)
    assert "D-A" in render_summary(stats)


def test_percentiles_use_all_six_protocols_and_half_credit_for_other_tied_scores():
    results = analyze([_row()])
    arms = results["arms"]
    assert arms["C"]["wins_over_baseline"] == 0
    assert arms["C"]["percentile"] == 30
    assert arms["D"]["percentile"] == 80
    assert arms["E"]["percentile"] == 60
    assert results["overlap"]["A-B"] == {"same_card": 0, "same_protocol": 1}
    assert results["agreement"]["mean_shared_protocols"] == 1
    assert results["contrasts"]["B-A"]["percentile"]["ties"] == 1
    assert results["contrasts"]["B-A"]["percentile"]["sign_flip_p"] == 1
    assert results["contrasts"]["B-A"]["blind"]["wins"] == 1
    assert results["agreement"]["pairwise_review_mad"] == 0


def test_opposing_ratings_are_visible_under_equal_pooled_scores():
    row = _row()
    for r in row["reviews"][2:]:
        r["scores"] = [[6 - x for x in score] for score in r["scores"]]
    results = analyze([row])
    assert results["contrasts"]["D-A"]["by_model"] == {"m1": 4, "m2": -4}
    assert results["contrasts"]["D-A"]["blind"]["mean"] == 0
    assert results["arms"]["D"]["dimensions"]["importance"] == 3
    assert results["agreement"]["pairwise_review_mad"] > 0


def test_cluster_interval_resamples_whole_domains():
    rows = [_row(d, i) for d in (0, 1) for i in (0, 1)]
    rows[0]["choices"]["D"] = 3
    rows[1]["choices"]["D"] = 5
    result = analyze(rows)["contrasts"]["D-A"]["blind"]
    assert result["ci95"] == [2.5, 4]
    assert result["mean"] == 3.25
    assert result["sign_flip_p"] == .5
    assert result["wins"] == 4


@pytest.mark.parametrize("damage", ["range", "model", "arm", "duplicate", "scores", "pool", "review"])
def test_malformed_pairs_are_rejected(damage):
    first = _row()
    second = _row(1)
    if damage == "range":
        first["reviews"][0]["scores"][0][0] = True
    if damage == "model":
        first["reviews"][1]["model"] = "third"
    if damage == "arm":
        first["choices"]["B"] = 2
    if damage == "duplicate":
        first["id"] = second["id"]
    if damage == "scores":
        first["final"]["scores"]["b"] = float("nan")
    if damage == "pool":
        first["proposals"][3]["protocol_id"] = "d"
    if damage == "review":
        first["reviews"].pop()
    with pytest.raises(ValueError):
        analyze([first, second])


def test_open_ideas_have_no_protocol_metrics():
    from agentic_research.taste_stats import analyze_open, render_open_summary

    rows = [_row(d) for d in range(6)]
    for row in rows:
        del row["choices"]["E"], row["pilot"], row["final"]
        row["proposals"] = [{"protocol_id": "placeholder"} for _ in range(6)]
    stats = analyze_open(rows)
    assert stats["n"] == 6
    assert set(stats["arms"]) == {"A", "B", "C", "D", "plain_pool", "spark_pool"}
    assert stats["contrasts"]["D-A"]["blind"]["mean"] == 4
    assert stats["contrasts"]["pool"]["blind"]["mean"] == pytest.approx(4 - 5 / 3)
    assert stats["arms"]["D"]["by_model"]["m1"] == 5
    assert stats["arms"]["D"]["dimensions"]["nonobvious"] == 5
    assert all(field not in json.dumps(stats) for field in
               ("placeholder", "protocol", "percentile", "delta_pp", "wins_over_baseline", "E-D"))
    assert "Arena + pilot" not in render_open_summary(stats)
    assert "No experiments were run" in render_summary(stats)
    with pytest.raises(ValueError, match="arm"):
        analyze_open([_row()])
