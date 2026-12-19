"""Use synthetic replacements to exercise every registered estimator without inspecting real outcomes."""

import json

import pytest

from agentic_research import taste_pilot as pilot


def test_registry_is_fresh_and_outcome_free():
    cases = pilot.cases()
    assert len({row["id"] for row in cases}) == 12
    for row in cases:
        assert set(row) == {"id", "domain", "dataset", "topic", "objective", "protocols"}
        assert len({p["id"] for p in row["protocols"]}) == 6
        assert all(set(p) == {"id", "description"} for p in row["protocols"])
    cases[0]["protocols"].clear()
    assert len(pilot.cases()[0]["protocols"]) == 6


def test_invalid_pilot_requests_never_load_data(monkeypatch):
    monkeypatch.setattr(pilot, "_data", lambda _: pytest.fail("invalid request"))
    task = pilot.cases()[0]
    for ids in [[], ["unknown"], ["centroid", "centroid"]]:
        with pytest.raises(ValueError, match="protocol"):
            pilot.run_pilot(task, "pilot", ids)
    with pytest.raises(ValueError, match="case"):
        pilot.run_pilot({**task, "domain": "other"}, "pilot")
    with pytest.raises(ValueError, match="pilot or final"):
        pilot.run_pilot(task, "search")


@pytest.fixture
def synthetic(monkeypatch):
    pytest.importorskip("sklearn")
    import numpy as np

    x = np.random.default_rng(44).normal(size=(480, 16))
    y = (x[:, 0] + 0.35 * x[:, 1] > 0).astype(int)
    monkeypatch.setattr(pilot, "_data", lambda _: (x, y))
    return x, y


def test_pilot_and_final_row_pools_are_disjoint(synthetic):
    _, y = synthetic
    sets = {}
    for split in ("pilot", "final"):
        sets[split] = set()
        for seed in pilot._SEEDS:
            train, test = pilot._indices(y, split, seed)
            assert set(train).isdisjoint(test)
            sets[split].update(train)
            sets[split].update(test)
    assert sets["pilot"].isdisjoint(sets["final"])
    assert len(sets["pilot"] | sets["final"]) == len(y)


@pytest.mark.parametrize("case", pilot.cases()[::2], ids=lambda c: c["id"])
def test_every_intervention_and_pilot_subset_are_paired(case, synthetic):
    x, y = synthetic
    original = x.copy(), y.copy()
    full = pilot.run_pilot(case, "pilot")
    keys = [p["id"] for p in case["protocols"]]
    assert set(full["scores"]) == set(keys)
    assert len(full["per_seed"]) == 3
    assert all(0 <= score <= 1 for score in full["scores"].values())
    assert 0 <= full["baseline"] <= 1
    subset = pilot.run_pilot(case, "pilot", [keys[-1], keys[0]])
    assert subset["baseline"] == full["baseline"]
    for key in (keys[-1], keys[0]):
        assert subset["scores"][key] == full["scores"][key]
    assert (x == original[0]).all() and (y == original[1]).all()
    json.dumps(full, allow_nan=False)
