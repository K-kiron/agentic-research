"""Paired study contracts use only closed model responses and measured JSON."""

import json
import random

import pytest

from agentic_research import experiment_contract as contract


def plan(**updates):
    request = dict(applicable=True, hypothesis="A shorter queue reduces delay", method="Run both policies",
                   controls="The arrival stream is shared", limits="Synthetic workload", metric="P95 delay",
                   unit="ms", direction="lower", threshold=2, samples=8,
                   parameters={"queues": 8, "shape": 1.5, "balanced": False, "traffic": "mixed"})
    request.update(updates)
    return contract.design(request)


def observations(values):
    return json.dumps({"observations": [
        dict(seed=i, baseline=x, candidate=y) for i, (x, y) in enumerate(values)
    ]})


SEEDS = list(range(8))


def test_design_freezes_flat_parameters_and_rejects_scope_changes():
    params = {"trials": 64}
    value = plan(parameters=params, samples=64)
    params["trials"] = 128
    assert value["parameters"] == {"trials": 64}
    assert value["samples"] == 64
    assert "applicable" not in value
    with pytest.raises(ValueError):
        plan(applicable=False)
    with pytest.raises(ValueError):
        plan(command="ignored")


@pytest.mark.parametrize("change", [
    dict(applicable=1), dict(hypothesis=""), dict(method=" "), dict(controls=None),
    dict(limits="a" * 3001), dict(metric="\ud800"), dict(unit=2), dict(direction="minimize"),
    dict(threshold=True), dict(threshold=-1), dict(threshold=float("nan")), dict(threshold=float("inf")),
    dict(samples=8.0), dict(samples=True), dict(samples=7), dict(samples=65),
    dict(parameters=None), dict(parameters={"n": [1, 2]}), dict(parameters={"a": {"nested": 0}}),
    dict(parameters={"b": float("-inf")}), dict(parameters={"x": "a" * 513}),
    dict(parameters={"": 1}), dict(parameters={str(i): i for i in range(33)}),
])
def test_malformed_design_is_rejected(change):
    with pytest.raises(ValueError):
        plan(**change)


def test_source_is_opaque_to_the_host():
    # An ordinary syntax error should be diagnosed by the isolated interpreter.
    program = "def solve(:\n  pass\n"
    assert contract.source({"source": program}) == program
    longest = "#" * 65536
    assert contract.source({"source": longest}) == longest


@pytest.mark.parametrize("answer", [
    None, {}, {"source": False}, {"source": "\n "}, {"source": "```python\npass\n```"},
    {"source": "pass", "args": []}, {"source": "\x00"}, {"source": "试" * 22000},
])
def test_reject_invalid_program_envelopes(answer):
    with pytest.raises(ValueError):
        contract.source(answer)


def test_agent_commentary_cannot_set_the_verdict():
    review = dict(analysis="Compare tails", next_step="Test another budget")
    assert contract.review(review) == review
    analysis = dict(finding="No improvement", limitations="Synthetic data", next_step="Collect traces")
    assert contract.analysis(analysis) == analysis
    for validator, valid in [(contract.review, review), (contract.analysis, analysis)]:
        with pytest.raises(ValueError):
            validator(dict(valid, verdict="supported"))
        with pytest.raises(ValueError):
            validator(dict(valid, next_step=""))


def test_pilot_does_not_release_a_test_result():
    output = observations([(10, 6)] * 8)
    assert contract.score(output, plan(), SEEDS, final=False) == dict(
        n=8, baseline=10, candidate=6, effect=4, ci=None, verdict="pilot")


def test_interval_resamples_whole_pairs_and_uses_registered_units():
    # Independently resampling the two arms would give a very wide interval.
    waiting = observations([(i * 100 + 3, i * 100 + 1) for i in range(8)])
    result = contract.score(waiting, plan(), SEEDS, final=True)
    assert result == dict(n=8, baseline=353, candidate=351, effect=2, ci=[2, 2], verdict="supported")

    quality = plan(hypothesis="A filter improves precision", metric="Precision", unit="fraction",
                   method="Compare rankings", controls="Match queries", threshold=0.25, direction="higher")
    ranking = observations([(0.5, 0.625)] * 8)
    out = contract.score(ranking, quality, SEEDS, final=True)
    assert out["effect"] == 0.125
    assert out["verdict"] == "not_supported"


@pytest.mark.parametrize("pair, verdict", [((1, 1), "not_supported"), ((2, 1), "supported"),
                                            ((1, 2), "not_supported")])
def test_zero_threshold_requires_positive_improvement(pair, verdict):
    out = contract.score(observations([pair] * 8), plan(threshold=0), SEEDS, final=True)
    assert out["verdict"] == verdict


@pytest.mark.parametrize("pair, threshold", [((0.29, 0), 0.29), ((0.3, 0.2), 0.1)])
def test_decimal_improvement_at_threshold_is_supported(pair, threshold):
    result = contract.score(observations([pair] * 8), plan(threshold=threshold), SEEDS, final=True)
    assert result["verdict"] == "supported"
    assert result["ci"] == [threshold, threshold]
    assert result["effect"] == threshold


def test_straddling_interval_and_seed_order_invariance():
    output = observations([(0, 5)] * 4 + [(10, 0)] * 4)
    before = random.getstate()
    result = contract.score(output, plan(), SEEDS, final=True)
    assert result["ci"][0] < 2 < result["ci"][1]
    assert result["verdict"] == "inconclusive"
    data = json.loads(output)
    data["observations"].reverse()
    assert contract.score(json.dumps(data), plan(), SEEDS[::-1], final=True) == result
    assert random.getstate() == before


@pytest.mark.parametrize("bad", [
    None, "[]", "debug\n{}", '{"observations": [], "verdict":"supported"}',
    observations([(1, 2)] * 8).replace('"baseline": 1', '"baseline": 0, "baseline": 1', 1),
    '{"observations": NaN}', '{"observations": 1e999}', '[[' * 1500, " " * 65537,
    '{"private label":1,"private label":2}',
])
def test_reject_untrusted_output_without_echoing_it(bad):
    with pytest.raises(ValueError) as error:
        contract.score(bad, plan(), SEEDS, final=False)
    assert "private label" not in str(error.value)


@pytest.mark.parametrize("change", [
    {"seed": False}, {"seed": 0.0}, {"seed": 1}, {"seed": 99}, {"candidate": True},
    {"baseline": "1"}, {"baseline": float("inf")}, {"baseline": 1e308}, {"candidate": None},
    {"verdict": "supported"},
])
def test_every_expected_seed_must_have_one_finite_pair(change):
    data = json.loads(observations([(10, 5)] * 8))
    data["observations"][0].update(change)
    with pytest.raises(ValueError):
        contract.score(json.dumps(data), plan(), SEEDS, final=True)


def test_reject_incomplete_or_ambiguous_assignments():
    output = observations([(10, 5)] * 8)
    for seeds in (SEEDS[:-1], [0] * 8, [False] + SEEDS[1:], None):
        with pytest.raises(ValueError):
            contract.score(output, plan(), seeds, final=True)
    with pytest.raises(ValueError):
        contract.score(observations([(10, 5)] * 7), plan(), SEEDS, final=True)
    with pytest.raises(ValueError):
        contract.score(output, plan(), SEEDS, final="yes")


def method(test):
    return dict(test=test, rationale="Preserve pairing within each item", unit="Independent document")


def compare(test, pairs, *, threshold=0, direction="higher", final=True):
    study = plan(analysis=method(test), samples=len(pairs), threshold=threshold, direction=direction)
    return contract.score(observations(pairs), study, list(range(len(pairs))), final=final)


def test_analysis_is_registered_and_checked_again_at_scoring():
    original = method("paired_t")
    study = plan(analysis=original)
    original["test"] = "sign"
    assert study["analysis"] == method("paired_t")
    study["analysis"]["p_value"] = 0
    with pytest.raises(ValueError):
        contract.score(observations([(1, 0)] * 8), study, SEEDS, final=True)


@pytest.mark.parametrize("spec", [
    None, [], {}, method("wilcoxon"), method([]), dict(method("sign"), rationale=" "),
    dict(method("sign"), unit=0), dict(method("sign"), alpha=0.2), dict(method("sign"), alternative="greater"),
])
def test_analysis_requires_closed_method_rationale_and_unit(spec):
    with pytest.raises(ValueError):
        plan(analysis=spec, threshold=0)


@pytest.mark.parametrize("test", ["sign", "mcnemar"])
def test_exact_direction_tests_require_zero_margin(test):
    with pytest.raises(ValueError, match="threshold"):
        plan(analysis=method(test), threshold=0.01)


@pytest.mark.parametrize("test", ["paired_bootstrap", "paired_t", "sign", "mcnemar"])
def test_pilot_records_method_without_inference(test):
    result = compare(test, [(0, 1)] * 8, final=False)
    assert result["test"] == test and result["effective_n"] == 8
    assert result["verdict"] == "pilot" and result["effect"] == 1
    assert result["ci"] is result["p_value"] is result.get("win_ci") is None


def test_explicit_bootstrap_retains_legacy_decision():
    pairs = [(1, 2), (2, 5)] * 4
    result = compare("paired_bootstrap", pairs, threshold=1)
    old = contract.score(observations(pairs), plan(direction="higher", threshold=1), SEEDS, final=True)
    assert {k: result[k] for k in old} == old
    assert result["test"] == "paired_bootstrap" and result["p_value"] is None
    assert result["estimand"] == "mean_improvement"


# Reference probabilities from SciPy ttest_1samp and binomtest on paired differences.
@pytest.mark.parametrize("threshold, p, verdict", [
    (0, 0.001258320233936303, "supported"), (1, 0.00492380425220166, "supported"),
    (4.5, 1, "inconclusive"), (8, 0.00492380425220166, "not_supported"),
])
def test_paired_t_compares_the_mean_difference_to_the_registered_threshold(threshold, p, verdict):
    result = compare("paired_t", [(101*i, 100*i) for i in range(1, 9)], threshold=threshold, direction="lower")
    assert result["effect"] == 4.5 and result["effective_n"] == 8
    assert result["p_value"] == pytest.approx(p, rel=1e-11)
    # Inverting the t tail at 50-digit precision gives t(7, .975) = 2.364624251592785...
    assert result["ci"] == pytest.approx([2.452175327715882, 6.547824672284118], rel=1e-12)
    assert result["verdict"] == verdict


def test_paired_t_includes_ties_and_avoids_overflow():
    values = [1, 2, 0, -1, -2, 1.5, 2, 3.5, -2, 1, 1, -1, 0]
    for scale in (1e-90, 1, 1e99):
        result = compare("paired_t", [(0, v*scale) for v in values], threshold=0.01*scale)
        assert result["p_value"] == pytest.approx(0.34370181459224936, rel=1e-11)
        assert [x/scale for x in result["ci"]] == pytest.approx([-0.5364734638742356, 1.4595503869511588])
        assert result["effective_n"] == 13 and result["verdict"] == "inconclusive"


def test_paired_t_zero_variance_is_undefined_even_with_large_improvement():
    result = compare("paired_t", [(i, i+3) for i in range(8)])
    assert result["reason"] == "zero_variance"
    assert result["p_value"] is result["ci"] is None and result["verdict"] == "inconclusive"


def test_sign_test_ignores_ties_and_large_outlier_magnitude():
    pairs = [(0, 1)] * 9 + [(100, 0), (3, 3), (4, 4)]
    result = compare("sign", pairs)
    assert result["n"] == 12 and result["effective_n"] == 10
    assert [result[k] for k in ("wins", "losses", "ties")] == [9, 1, 2]
    assert result["estimand"] == "conditional_win_probability" and result["win_rate"] == 0.9
    assert result["p_value"] == 0.021484375 and result["alpha"] == 0.05
    assert result["win_ci"] == pytest.approx([0.5549838829718047, 0.9974714214555375], abs=1e-11)
    assert result["effect"] < 0 and result["ci"] is None and result["verdict"] == "supported"
    mirror = compare("sign", pairs, direction="lower")
    assert mirror["p_value"] == result["p_value"] and mirror["verdict"] == "not_supported"


@pytest.mark.parametrize("test", ["sign", "mcnemar"])
def test_no_discordance_requires_inconclusive_result(test):
    result = compare(test, [(1, 1), (0, 0)] * 4)
    assert result["effective_n"] == 0 and result["ties"] == 8
    assert result["p_value"] is result["win_rate"] is result["win_ci"] is None
    assert result["verdict"] == "inconclusive" and result["reason"] == "all_ties"


def test_exact_mcnemar_counts_only_changed_binary_pairs():
    result = compare("mcnemar", [(1, 0)] * 8 + [(1, 1), (0, 0)], direction="lower")
    assert result["wins"] == result["effective_n"] == 8 and result["ties"] == 2
    assert result["p_value"] == 2/256 and result["verdict"] == "supported"
    assert result["win_ci"] == pytest.approx([0.6305833524471808, 1], abs=1e-11)
    result = compare("mcnemar", [(1, 0)] * 2 + [(1, 1)] * 6)
    assert result["win_ci"] == pytest.approx([0, 0.841886116991607], abs=1e-11)
    assert result["p_value"] == 0.5 and result["verdict"] == "inconclusive"
    result = compare("mcnemar", [(0, 1), (1, 0)] * 4)
    assert result["p_value"] == 1 and result["verdict"] == "inconclusive"


@pytest.mark.parametrize("pair", [(1, 0.25), (2, 1), (-1, 0), (1, 2)])
def test_mcnemar_rejects_nonbinary_values_even_during_development(pair):
    with pytest.raises(ValueError, match="binary"):
        compare("mcnemar", [pair] * 8, final=False)
