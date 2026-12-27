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
