"""Predeclared paired analyses share a single set of measured observations."""

import json
from math import sqrt
from random import Random

import pytest

from agentic_research import experiment_contract as contract


def bootstrap(resamples=2000, seed=42, alpha=0.05):
    return dict(test="paired_bootstrap", resamples=resamples, seed=seed, alpha=alpha)


def method(primary=None, check=None, rule="require_agreement"):
    return dict(primary or bootstrap(), sensitivity=check or bootstrap(10000), rule=rule,
                unit="Independent text block", rationale="Preserve within-block pairing")


def plan(spec, **changes):
    proposal = dict(applicable=True, hypothesis="An attention block helps repetition",
                    method="Measure both arms", controls="Shared prefixes", limits="Small sample",
                    metric="gain", unit="nats/token", direction="higher", threshold=0, samples=8,
                    parameters={"layer_index": 2}, analysis=spec)
    proposal.update(changes)
    return contract.design(proposal)


def compare(spec, values, *, final=True, **changes):
    rows = [dict(seed=i, baseline=0, candidate=x) for i, x in enumerate(values)]
    registered = plan(spec, samples=len(rows), **changes)
    output = json.dumps(dict(observations=rows[::-1]))
    return contract.score(output, registered, list(range(len(rows))), final=final)


def reference_bounds(values, draws, seed, alpha):
    # Reference percentile interpolation on integer pair differences.
    rng = Random(seed)
    n = len(values)
    ordered = sorted(sum(rng.choices(values, k=n)) / n for _ in range(draws))

    def percentile(probability):
        pos = (draws - 1) * probability
        i = int(pos)
        return ordered[i] + (pos - i) * (ordered[i+1] - ordered[i])

    return [percentile(alpha / 2), percentile(1 - alpha / 2)]


@pytest.mark.parametrize("alpha", [0.01, 0.02, 0.05, 0.10])
def test_bootstrap_executes_each_registered_setting_on_seed_ordered_pairs(alpha):
    values = [1, 2, -6, 10, 2, 17, 23, -18, 16, -4]
    spec = method(bootstrap(1000, 0, alpha), bootstrap(10000, 2147483647, alpha))
    result = compare(spec, values)
    assert result["ci"] == result["primary"]["ci"]
    assert result["rule"] == "require_agreement"
    for key, settings in [("primary", spec), ("sensitivity", spec["sensitivity"])]:
        side = result[key]
        for field in ("test", "alpha", "resamples", "seed"):
            assert side[field] == settings[field]
        assert side["n"] == side["effective_n"] == len(values)
        assert side["effect"] == result["effect"]
        expected = reference_bounds(values, settings["resamples"], settings["seed"], alpha)
        assert side["ci"] == pytest.approx(expected)


def test_legacy_replay_keeps_the_original_implicit_settings_and_schema():
    legacy = dict(test="paired_bootstrap", unit="Independent block", rationale="Estimate mean improvement")
    values = [1, -2, 3, 5, 4, 3, 12, 8]
    params = {"bootstrap_resamples": 10000, "alpha": 0.05, "layer_index": 2}
    old = compare(legacy, values, parameters=params)
    new = compare(method(), values, parameters=contract.measurement_parameters(params))
    assert old["ci"] == pytest.approx(reference_bounds(values, 2000, 42, 0.05))
    assert {k: new["primary"][k] for k in old} == old
    assert new["sensitivity"]["ci"] == pytest.approx(reference_bounds(values, 10000, 42, 0.05))
    assert contract.measurement_parameters(params) == {"layer_index": 2}
    assert params["bootstrap_resamples"] == 10000
    assert all(key not in old for key in ("agreement", "rule", "primary", "sensitivity", "resamples", "seed"))


def test_no_inference_or_agreement_during_pilot():
    result = compare(method(check=dict(test="paired_t", alpha=0.02)), [5] * 8, final=False)
    assert result["agreement"] is None
    for side in (result, result["primary"], result["sensitivity"]):
        assert side["effect"] == 5 and side["verdict"] == "pilot"
        assert side["ci"] is side["p_value"] is None


@pytest.mark.parametrize("rule,verdict", [
    ("report_only", "supported"), ("require_agreement", "inconclusive"),
])
def test_threshold_equality_and_zero_variance_disagreement(rule, verdict):
    spec = method(check=dict(test="paired_t", alpha=0.05), rule=rule)
    result = compare(spec, [-0.1] * 8, direction="lower", threshold=0.1)
    assert result["primary"]["verdict"] == "supported"
    assert result["sensitivity"]["reason"] == "zero_variance"
    assert result["agreement"] is False and result["verdict"] == verdict
    zero = compare(method(), [0] * 8)
    assert zero["verdict"] == "not_supported" and zero["agreement"] is True


def test_paired_t_uses_registered_threshold_and_alpha_for_decision_and_interval():
    spec = method(dict(test="paired_t", alpha=0.01), dict(test="paired_t", alpha=0.10))
    result = compare(spec, list(range(1, 9)), threshold=2)
    assert result["primary"]["p_value"] == result["sensitivity"]["p_value"]
    assert 0.01 < result["p_value"] < 0.10
    assert result["verdict"] == result["primary"]["verdict"] == "inconclusive"
    assert result["sensitivity"]["verdict"] == "supported"
    # Two-sided t critical values at seven degrees of freedom.
    for key, critical in [("primary", 3.499483297), ("sensitivity", 1.894578605)]:
        margin = critical * sqrt(6 / 8)
        assert result[key]["ci"] == pytest.approx([4.5 - margin, 4.5 + margin])


@pytest.mark.parametrize("test", ["sign", "mcnemar"])
def test_exact_tests_keep_ties_out_and_never_upgrade_primary(test):
    spec = method(dict(test=test, alpha=0.01), dict(test=test, alpha=0.05), rule="report_only")
    result = compare(spec, [1] * 6 + [0, 0])
    assert result["effective_n"] == 6 and result["ties"] == 2
    assert result["p_value"] == 2 / 64
    assert result["verdict"] == result["primary"]["verdict"] == "inconclusive"
    assert result["sensitivity"]["verdict"] == "supported" and result["agreement"] is False
    assert result["primary"]["win_ci"] == pytest.approx([(0.01 / 2)**(1 / 6), 1])
    assert result["sensitivity"]["win_ci"] == pytest.approx([(0.05 / 2)**(1 / 6), 1])
    ties = compare(spec, [0] * 8)
    assert ties["agreement"] is True and ties["verdict"] == "inconclusive"


@pytest.mark.parametrize("bad", [
    dict(rule="accept_either"), dict(sensitivity=None), dict(sensitivity=[]), dict(sensitivity=bootstrap()),
    dict(sensitivity=dict(test="sign", alpha=0.05)),
    dict(sensitivity=dict(test="paired_t", alpha=0.02, seed=1)),
    dict(sensitivity=dict(test="paired_bootstrap", alpha=0.05)), dict(sensitivity=bootstrap(50001)),
    dict(sensitivity=dict(test="paired_t", alpha=True)), dict(sensitivity=bootstrap(1000, 2147483648)),
    dict(alpha=0.025), dict(alpha=float("nan")), dict(seed=False), dict(seed=-1), dict(seed=1.0),
    dict(resamples=999), dict(resamples=50001), dict(resamples=True), dict(resamples=2000.0),
    dict(test="paired_t"), dict(alternative="less"), dict(test=[]), dict(sensitivity={"unknown": 1}),
])
def test_closed_registration_rejects_unsupported_parameters_and_mismatched_estimands(bad):
    with pytest.raises(ValueError):
        plan(dict(method(), **bad))


def test_reject_switching_exact_tests_even_though_both_count_wins():
    with pytest.raises(ValueError):
        plan(method(dict(test="mcnemar", alpha=0.05), dict(test="sign", alpha=0.01)))


@pytest.mark.parametrize("key", [
    "bootstrap_resamples", "alpha", "bootstrapSeed", "sensitivity", "confidence_level",
    "n_resamples", "seed", "tie_rule", "alternative", "threshold", "test",
])
def test_program_parameters_cannot_shadow_registered_analysis(key):
    with pytest.raises(ValueError):
        plan(method(), parameters={key: 42})


def test_nested_settings_are_copied_then_checked_again_at_scoring():
    spec = method(check=bootstrap(50000))
    registered = plan(spec)
    spec["sensitivity"]["resamples"] = 20
    assert registered["analysis"]["sensitivity"]["resamples"] == 50000
    registered["analysis"]["sensitivity"]["seed"] = -1
    with pytest.raises(ValueError, match="seed"):
        contract.score("{}", registered, list(range(8)), final=True)
