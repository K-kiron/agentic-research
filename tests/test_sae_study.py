"""Local deterministic measurement fixtures. No model weights or remote calls."""

import json

import numpy as np
import pytest

from agentic_research import sae_study
from agentic_research.lab_protocol import Estimator
from agentic_research.sae_study import final, pilot


KERNEL = Estimator("""def slopes(xy, xx, wxy, wxx):
    return xy / xx, wxy / wxx

def effect(plus, minus, step):
    return (plus - minus) / (2 * step)
""")


def quiet(message, *, completed, total):
    assert message and 0 <= completed <= total


class Fixture:
    def __init__(self):
        self.metadata = {"model": "fixture", "weights": [1, 2]}
        self.calls = []
        self.rows = []
        for label in "AB":
            for length in (6, 10):
                group = f"{label}-{length}"
                for i in range(64):
                    key = f"{group}-{i}"
                    self.rows.append(dict(id=key, word=key, prompt=f"Question {key}", label=label,
                                          group=group, token_count=length, index=i))
        self.effect = 0.25
        self.curvature = 0.0
        self.active = 5
        self.offset = 0.0

    def examples(self, seed):
        return self.rows

    def measure(self, rows, feature=None, delta=0.0):
        self.calls.append(([r["id"] for r in rows], feature, delta))
        sign = np.array([1 if r["label"] == "A" else -1 for r in rows])
        x = 3 + sign + np.array([(r["index"] % 11) * 0.06 + r["token_count"] * 0.05 for r in rows])
        # The group offset biases pooled OLS, but the common within-cell slope is 0.25.
        y = sign * 3 + 0.25 * x + self.offset
        if feature is None:
            a = x[:, None] * np.arange(1, 6)
            a[:, self.active:] = 0
            return y, np.column_stack([np.zeros(len(x)), np.ones(len(x)), a])
        step = delta / (feature - 1)
        return y + self.effect * step + self.curvature * step**3, None


def test_paired_losses_on_four_frozen_directions_with_disjoint_holdout():
    backend = Fixture()
    events = []

    def progress(msg, **counts):
        events.append((msg, counts))

    pre = pilot(backend, {}, KERNEL, progress)
    s = pre["summary"]
    assert s["eligible"] == 5 and s["accuracy"] == 1.0
    assert s["verdict"] == "pilot" and s["ci"] is None and s["directions"] == [2]
    assert len(backend.calls) == s["calls"] == 5
    assert events[-1][1] == {"completed": 5, "total": 5}
    dev = pre["data"]
    assert [f["id"] for f in dev["eligible_ranking"]] == [2, 3, 4, 5, 6]
    assert all(ids == backend.calls[0][0] for ids, _, _ in backend.calls)
    assert [len(set(ids)) for ids, _, _ in backend.calls] == [128] * 5
    features = pre["selection"]["features"]
    assert [f["id"] for f in features] == [2, 3, 4, 5]
    for f in features:
        x = np.array(dev["activations"][str(f["id"])])
        y = dev["baseline"]
        pooled = np.linalg.lstsq(np.column_stack([x, np.ones(len(x))]), y, rcond=None)[0][0]
        assert f["pooled"] == pytest.approx(pooled)
        assert f["within"] == pytest.approx(0.25 / (f["id"] - 1))
        assert f["sd"] == pytest.approx(x.std(ddof=1))

    sealed = json.loads(json.dumps(pre["selection"], allow_nan=False))
    result = final(backend, {}, KERNEL, sealed, progress)
    json.dumps(result, allow_nan=False)
    out, data = result["summary"], result["data"]
    assert "eligible_ranking" not in data
    assert out["calls"] == 17 and events[-1][1] == {"completed": 17, "total": 17}
    assert out["directions"] == [2, 3, 4, 5]
    assert all(ids == backend.calls[5][0] for ids, _, _ in backend.calls[5:])
    for key in ("id", "word", "prompt"):
        assert {r[key] for r in dev["rows"]}.isdisjoint(r[key] for r in data["rows"])
    assert out["verdict"] == "supported" and out["valid"] and out["ci"] == pytest.approx([1.0, 1.0])
    assert out["within_mae"] == pytest.approx(0)
    assert out["reduction"] == pytest.approx(1)
    errors = []
    for f, obs in zip(features, data["interventions"], strict=True):
        deltas = [e["delta"] for e in obs["edits"]]
        assert deltas == pytest.approx(f["sd"] * np.array([0.1, -0.1, 0.05, -0.05]))
        for edit in obs["edits"]:
            actual = np.array(edit["scores"]) - data["baseline"]
            errors.extend(abs(actual - f["pooled"] * edit["delta"]))
    assert out["pooled_mae"] == pytest.approx(np.mean(errors))


def test_iteration_only_changes_dose_and_does_not_infer_success_from_pilot():
    backend = Fixture()
    a = pilot(backend, {}, KERNEL, quiet)
    config = {"epsilon": 0.05}
    b = pilot(backend, config, KERNEL, quiet)
    assert a["selection"]["features"] == b["selection"]["features"]
    assert a["data"]["rows"] == b["data"]["rows"]
    assert b["summary"]["pooled_mae"] == pytest.approx(a["summary"]["pooled_mae"] / 2)
    # Dev evidence alone would have favored the within-cell estimate.
    backend.effect = 3.0
    out = final(backend, config, KERNEL, b["selection"], quiet)["summary"]
    assert out["verdict"] == "not_supported" and out["ci"][1] < 0.5
    assert len(backend.calls) == 27


@pytest.mark.parametrize("mode", ["joint", "full"])
def test_preregistered_dose_and_separate_sensitivity(mode):
    backend = Fixture()
    # Vary derivatives across doses, staying inside the stability limit.
    backend.curvature = 2
    cfg = {"analysis_mode": mode}
    pre = pilot(backend, cfg, KERNEL, quiet)
    assert pre["selection"]["config"]["analysis_mode"] == mode
    assert pre["summary"]["analysis_mode"] == mode
    result = final(backend, cfg, KERNEL, pre["selection"], quiet)
    summary, data = result["summary"], result["data"]
    assert len(backend.calls) == 22 and summary["valid"]
    full, half = [], []
    for feature, obs in zip(pre["selection"]["features"], data["interventions"], strict=True):
        slopes = np.array([feature["pooled"], feature["within"]])
        for i, edit in enumerate(obs["edits"]):
            actual = np.array(edit["scores"]) - data["baseline"]
            (full if i < 2 else half).append(abs(actual[:, None] - slopes * edit["delta"]))
    pooled, within = np.mean(full if mode == "full" else full + half, axis=(0, 1))
    assert summary["pooled_mae"] == pytest.approx(pooled)
    assert summary["within_mae"] == pytest.approx(within)
    # This fixture gives the same errors on every prompt, so the CI is a point.
    assert summary["ci"] == pytest.approx([1 - within / pooled] * 2)
    hp, hw = np.mean(half, axis=(0, 1))
    assert summary["sensitivity"] == pytest.approx(dict(pooled_mae=hp, within_mae=hw, reduction=1 - hw / hp))
    assert summary["reduction"] != pytest.approx(summary["sensitivity"]["reduction"])


@pytest.mark.parametrize("mode", ["joint", "full"])
@pytest.mark.parametrize("fault", ["one_unstable_cell", "one_zero_cell"])
def test_cell_diagnostics_gate_full_dose_only(mode, fault):
    backend = Fixture()
    cfg = {"analysis_mode": mode}
    selection = pilot(backend, cfg, KERNEL, quiet)["selection"]
    # Groups are ordered by key, so A-10 is the first cell.
    if fault == "one_zero_cell":
        backend.effect = np.repeat([0.0, 0.25, 0.25, 0.25], 32)
    else:
        backend.curvature = np.repeat([15.0, 0.0, 0.0, 0.0], 32)
    out = final(backend, cfg, KERNEL, selection, quiet)["summary"]
    json.dumps(out, allow_nan=False)
    for direction in out["by_direction"]:
        cells = direction["cell_stability"]
        assert set(cells) == {"A-10", "A-6", "B-10", "B-6"}
        if fault == "one_zero_cell":
            assert cells["A-10"] is None
        else:
            assert cells["A-10"] > 0.25
        if mode == "full":
            assert direction["stability"] == cells["A-10"]
    if mode == "full":
        assert not out["valid"] and out["warnings"] and out["verdict"] == "inconclusive"
    else:
        assert out["valid"] and out["stability"] < 0.25


@pytest.mark.parametrize(("before", "after"), [({}, {"analysis_mode": "full"}), ({"analysis_mode": "full"}, {})])
def test_primary_dose_cannot_change_at_holdout(before, after):
    backend = Fixture()
    selection = pilot(backend, before, KERNEL, quiet)["selection"]
    with pytest.raises(ValueError, match="changed experiment inputs"):
        final(backend, after, KERNEL, selection, quiet)
    assert len(backend.calls) == 5


@pytest.mark.parametrize("fault", ["config", "slope", "metadata", "word", "group", "estimator"])
def test_invalidated_seals_block_any_holdout_measurement(fault):
    backend, cfg, estimator = Fixture(), {}, KERNEL
    selection = pilot(backend, cfg, estimator, quiet)["selection"]
    if fault == "config":
        cfg["epsilon"] = 0.03
    elif fault == "slope":
        selection["features"][0]["pooled"] += 1
    elif fault == "metadata":
        backend.metadata["weights"][0] += 1
    elif fault == "word":
        backend.rows[0]["word"] += "x"
    elif fault == "group":
        backend.rows[0]["label"] = "B"
    else:
        def estimator(*stats):
            return 0, 0
    with pytest.raises(ValueError):
        final(backend, cfg, estimator, selection, quiet)
    assert len(backend.calls) == 5


@pytest.mark.parametrize("fault", ["few_active", "unstable", "chance", "no_response"])
def test_weak_pilot_produces_no_usable_selection(fault):
    backend = Fixture()
    if fault == "few_active":
        backend.active = 3
    elif fault == "unstable":
        backend.curvature = 100
    elif fault == "no_response":
        backend.effect = 0.0
    else:
        backend.offset = 20
    pre = pilot(backend, {}, KERNEL, quiet)
    assert not pre["summary"]["valid"] and pre["summary"]["warnings"]
    if fault == "few_active":
        assert pre["summary"]["eligible"] == 3 and pre["summary"]["reduction"] is None
    with pytest.raises(ValueError, match="Invalid pilot"):
        final(backend, {}, KERNEL, pre["selection"], quiet)


@pytest.mark.parametrize("fault", ["unstable", "chance", "missing_support"])
def test_failed_final_diagnostic_overrides_interval_and_preserves_evidence(fault):
    backend = Fixture()
    pre = pilot(backend, {}, KERNEL, quiet)
    if fault == "unstable":
        backend.curvature = 100
    elif fault == "missing_support":
        backend.active = 0
    else:
        backend.offset = 20
    result = final(backend, {}, KERNEL, pre["selection"], quiet)
    out = result["summary"]
    assert out["verdict"] == "inconclusive" and not out["valid"] and out["warnings"]
    assert out["ci"][0] > 0.5 and len(result["data"]["interventions"]) == 4


def test_interval_containing_target_is_inconclusive_despite_valid_diagnostics():
    backend = Fixture()
    selection = pilot(backend, {}, KERNEL, quiet)["selection"]
    f = selection["features"][0]
    halfway = (f["within"] + 0.5 * f["pooled"]) / 1.5
    backend.effect = halfway + np.tile([-0.5, 0.5], 64)
    out = final(backend, {}, KERNEL, selection, quiet)["summary"]
    assert out["valid"] and out["reduction"] == pytest.approx(0.5)
    assert out["ci"][0] < 0.5 < out["ci"][1] and out["verdict"] == "inconclusive"


def test_perfect_pooled_prediction_has_no_defined_relative_reduction():
    backend = Fixture()
    selection = pilot(backend, {}, KERNEL, quiet)["selection"]
    backend.effect = selection["features"][0]["pooled"]
    out = final(backend, {}, KERNEL, selection, quiet)["summary"]
    assert not out["valid"] and out["pooled_mae"] == pytest.approx(0)
    assert out["ci"] is None and out["reduction"] is None and out["verdict"] == "inconclusive"


def test_bootstrap_pairs_prompts_and_balances_strata():
    cfg = dict(n_per_group=16, bootstrap=1000, seed=2)
    # Identical prompts inside each block. Unstratified draws would vary here.
    pooled = np.repeat([1, 2, 3, 4], 16)
    losses = np.column_stack([pooled, np.full_like(pooled, 1)])
    assert sae_study._interval(losses, cfg) == pytest.approx([0.6, 0.6])
    # A paired draw cancels prompt-specific scale.
    losses = np.arange(1, 65)[:, None] * np.array([1.0, 0.4])
    assert sae_study._interval(losses, cfg) == pytest.approx([0.6, 0.6])
    assert sae_study._interval(losses * 0, cfg) is None


@pytest.mark.parametrize("key", ["word", "id", "prompt", "token_count"])
def test_repeated_or_misaligned_examples_rejected_before_measurement(key):
    backend = Fixture()
    backend.rows[0][key] = backend.rows[-1][key]
    with pytest.raises(ValueError):
        pilot(backend, {}, KERNEL, quiet)
    assert backend.calls == []


def test_nonfinite_backend_and_incorrect_generated_derivative_fail_closed():
    backend = Fixture()
    backend.effect = np.nan
    with pytest.raises(ValueError, match="finite logit"):
        pilot(backend, {}, KERNEL, quiet)
    backend.effect = 1.0

    class Incorrect:
        __call__ = staticmethod(KERNEL)
        effect = staticmethod(lambda p, m, h: (p - m) / h)

    with pytest.raises(ValueError, match="central difference"):
        pilot(backend, {}, Incorrect(), quiet)


def test_timeout_stops_before_another_measurement(monkeypatch):
    backend = Fixture()
    monkeypatch.setattr(sae_study, "monotonic", iter([0, 31]).__next__)
    with pytest.raises(TimeoutError):
        pilot(backend, {}, KERNEL, quiet)
    assert len(backend.calls) == 1


@pytest.mark.parametrize("cfg", [{"n_per_group": 33}, {"bootstrap": 500}, {"seed": True},
                                 {"analysis_mode": "half"}, {"analysis_mode": None}, {"analysis_mode": []},
                                 {"epsilon": float("nan")}, {"epsilon": 0.51}, {"threshold": 0}])
def test_reject_unregistered_design(cfg):
    backend = Fixture()
    with pytest.raises(ValueError):
        pilot(backend, cfg, KERNEL, quiet)
    assert backend.calls == []
