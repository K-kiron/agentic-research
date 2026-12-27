"""Offline checks for model-supplied plans and executable estimators."""

from hashlib import sha256
from importlib import util
import math

import pytest

from agentic_research import lab_protocol as protocol


PLAN = dict(applicable=True, hypothesis="  误差下降 ", method="Compare paired errors",
            controls="Freeze the holdout", limits="One model", n_per_group=24, epsilon=0.1)
SLOPES = "def slopes(xy, xx, wxy, wxx):\n    return xy / xx, wxy / wxx\n"
EFFECT = "def effect(plus, minus, step):\n    return (plus - minus) / (2 * step)\n"


@pytest.mark.parametrize("n, epsilon", [(16, 0.04), (32, 0.25)])
def test_design_keeps_registered_settings_and_only_requested_fields(n, epsilon):
    response = dict(PLAN, n_per_group=n, epsilon=epsilon, seed=99, bootstrap=1, source="unused")
    plan, config = protocol.design(response)
    assert plan == dict(hypothesis="误差下降", method=PLAN["method"],
                        controls=PLAN["controls"], limits=PLAN["limits"])
    assert config == dict(seed=42, bootstrap=2000, n_per_group=n, epsilon=epsilon)


@pytest.mark.parametrize("invalid", [
    {"applicable": False}, {"applicable": 1}, {"hypothesis": " \n "}, {"method": None},
    {"controls": ["a"]}, {"limits": "a" * 3001}, {"n_per_group": 15}, {"n_per_group": 33},
    {"n_per_group": 16.0}, {"epsilon": 0.0399}, {"epsilon": 0.251}, {"epsilon": "0.1"},
    {"epsilon": math.inf}, {"epsilon": math.nan},
])
def test_rejects_out_of_scope_or_invalid_answers(invalid):
    with pytest.raises(protocol.ProtocolError):
        protocol.design(PLAN | invalid)


def test_missing_fields_and_boolean_numbers_are_not_coerced():
    with pytest.raises(protocol.ProtocolError):
        protocol.fields({"analysis": "ok"}, "analysis", "next_step")
    with pytest.raises(protocol.ProtocolError):
        protocol.number(True, 0, 1)


def test_digest_is_canonical_utf8_and_rejects_nonfinite_values():
    data = {"seed": 42, "plan": {"name": "分组", "ids": [2, 1]}}
    expected = '{"plan":{"ids":[2,1],"name":"分组"},"seed":42}'
    assert protocol.digest(data) == sha256(expected.encode()).hexdigest()
    assert protocol.digest(data) != protocol.digest(data | {"seed": 41})
    with pytest.raises(ValueError):
        protocol.digest({"epsilon": math.nan})


def test_estimator_interprets_equivalent_arithmetic_on_new_data():
    source = SLOPES + EFFECT.replace("(plus - minus) / (2 * step)", "(+plus + -minus) * 0.5 / step")
    estimate = protocol.Estimator(source)
    assert estimate(7.25, 2.5, -8, 5) == pytest.approx((2.9, -1.6))
    assert estimate.effect(-0.25, 0.5, 0.125) == pytest.approx(-3)
    with pytest.raises(protocol.ProtocolError):
        estimate.effect(1e308, -1e308, 0.1)


@pytest.mark.parametrize("source", [
    SLOPES.replace("xy / xx, wxy / wxx", "wxy / wxx, xy / xx") + EFFECT,
    SLOPES.replace("wxy / wxx", "wxy / xx") + EFFECT,
    SLOPES + EFFECT.replace("plus - minus", "minus - plus"),
    SLOPES + EFFECT.replace("2 * step", "step"),
])
def test_well_formed_but_incorrect_kernels_fail_reference_checks(source):
    with pytest.raises(protocol.ProtocolError, match="reference"):
        protocol.Estimator(source)


@pytest.mark.parametrize("source", [
    None, "def slopes(", SLOPES, SLOPES + EFFECT + "#" * 1600,
    "import math\n" + SLOPES + EFFECT,
    "@staticmethod\n" + SLOPES + EFFECT,
    SLOPES.replace("xy, ", "xy: float, ") + EFFECT,
    SLOPES.replace("wxx):", "wxx=1):") + EFFECT,
    SLOPES.replace("return", "n = 1\n    return") + EFFECT,
    SLOPES.replace("xy / xx, wxy / wxx", "xy / xx") + EFFECT,
    SLOPES + EFFECT.replace("step):", "step, *extra):"),
    SLOPES + EFFECT.replace("2 * step", "0"),
    SLOPES + EFFECT.rstrip() + " + 0" * 32,
])
def test_rejects_malformed_unbounded_or_non_declarative_programs(source):
    with pytest.raises(protocol.ProtocolError):
        protocol.Estimator(source)


@pytest.mark.parametrize("term", [
    "unknown", "plus.real", "abs(plus)", "True", "101", "step ** 2",
    "plus if step else minus", "[plus][0]", "(lambda: plus)()",
])
def test_forbidden_terms_cannot_hide_behind_a_zero_multiplier(term):
    source = SLOPES + EFFECT.rstrip() + f" + 0 * ({term})"
    with pytest.raises(protocol.ProtocolError):
        protocol.Estimator(source)


def test_availability_requires_all_local_files_and_extras(tmp_path, monkeypatch):
    monkeypatch.setenv("XUNZHENG_SAE_DIR", str(tmp_path))
    extras = {"torch", "numpy", "safetensors", "tokenizers", "transformers"}
    installed = extras.copy()
    monkeypatch.setattr(util, "find_spec", lambda name: object() if name in installed else None)
    assert protocol.weight_directory() == tmp_path
    files = ("config.json", "tokenizer.json", "model.safetensors", "sae_weights.safetensors", "cfg.json")
    for name in files:
        (tmp_path / name).touch()
    assert protocol.available()
    for name in files:
        path = tmp_path / name
        hidden = path.rename(tmp_path / "absent")
        assert not protocol.available()
        hidden.rename(path)
    for missing in extras:
        installed = extras - {missing}
        assert not protocol.available()
