"""The project ceiling must survive simultaneous requests, interruptions and forks."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from agentic_research import taste_budget
from agentic_research.budget import Budget, BudgetExceeded


def test_parallel_workers_have_one_ceiling(tmp_path):
    workers = [Budget(tmp_path, cap=1_000_000, holdback=200_000) for _ in range(12)]

    def reserve(i):
        try:
            workers[i].reserve(str(i), "judge", 200_000)
        except BudgetExceeded:
            return False
        return True

    with ThreadPoolExecutor(max_workers=len(workers)) as pool:
        assert sum(pool.map(reserve, range(len(workers)))) == 4
    ledger = Budget(tmp_path, cap=1_000_000, holdback=200_000)
    assert ledger.summary()["reserved"] == 800_000
    assert ledger.summary()["available"] == 0
    ledger.reserve("write", "synthesis", 200_000, final=True)
    ledger.settle("write", 180_000, tokens=10)
    assert ledger.summary() == dict(cap=1_000_000, spent=180_000, available=0, reserved=800_000,
                                    unknown=0, requests=5, tokens=10, holdback=20_000)
    assert ledger.breakdown() == [
        dict(role="judge", requests=4, spent=0, reserved=800_000, unknown=0, tokens=0),
        dict(role="synthesis", requests=1, spent=180_000, reserved=0, unknown=0, tokens=10),
    ]
    with pytest.raises(BudgetExceeded):
        ledger.reserve("again", "ideate", 1)
    with pytest.raises(ValueError, match="original"):
        Budget(tmp_path, cap=2_000_000)


def test_public_receipts_hide_provider_metadata_and_follow_reconciliation(tmp_path):
    ledger = Budget(tmp_path, cap=300)
    assert ledger.receipts() == []
    ledger.reserve("z", "judge", 80, details={"profile": "hidden", "model": "confidential"})
    ledger.reserve("a", "review", 90)
    ledger.reserve("m", "design", 70)
    ledger.settle("a", None)
    ledger.settle("z", 0, tokens=12, usage={"reported_model": "hidden"})
    rows = Budget.open(tmp_path).receipts()
    assert all(row["created"] for row in rows)
    assert [{k: v for k, v in row.items() if k != "created"} for row in rows] == [
        dict(id="m", role="design", hold=70, amount=None, tokens=0, status="reserved"),
        dict(id="a", role="review", hold=90, amount=None, tokens=0, status="unknown"),
        dict(id="z", role="judge", hold=80, amount=0, tokens=12, status="settled"),
    ]
    ledger.settle("a", 35, tokens=14)
    assert ledger.receipts()[1] == {**rows[1], "amount": 35, "tokens": 14, "status": "settled"}


def test_receipt_limit_does_not_trim_totals(tmp_path):
    ledger = Budget(tmp_path, cap=200)
    for index in range(101):
        ledger.reserve(str(index), "judge", 1)
    assert [row["id"] for row in ledger.receipts()] == [str(i) for i in range(100, 0, -1)]
    assert ledger.summary()["reserved"] == 101


def test_recovery_and_idempotent_adjustments(tmp_path):
    ledger = Budget(tmp_path, cap=100)
    ledger.reserve("job-1", "review", 80)
    with pytest.raises(ValueError, match="Duplicate"):
        ledger.reserve("job-1", "review", 80)
    resumed = Budget(tmp_path, cap=100)
    resumed.recover()
    resumed.recover()
    assert resumed.summary()["reserved"] == 0
    assert resumed.summary()["unknown"] == 80
    with pytest.raises(BudgetExceeded, match="Unresolved"):
        resumed.reserve("job-2", "review", 10)
    resumed.settle("job-1", 20, tokens=120)
    resumed.settle("job-1", 20, tokens=120)
    with pytest.raises(ValueError, match="Conflicting"):
        resumed.settle("job-1", 30)
    with pytest.raises(ValueError, match="Unknown"):
        resumed.settle("never-reserved", 40)
    resumed.increase(35, "pi-1")
    ledger.increase(35, "pi-1")
    with pytest.raises(ValueError, match="Conflicting"):
        ledger.increase(40, "pi-1")
    assert ledger.summary()["available"] == 115
    assert ledger.summary()["unknown"] == 0
    with pytest.raises(BudgetExceeded):
        ledger.reserve("job-2", "review", 90, role_limit=100)
    ledger.reserve("job-2", "review", 80, role_limit=100)
    ledger.settle("job-2", 130)
    assert resumed.summary()["spent"] == 150
    with pytest.raises(BudgetExceeded):
        ledger.reserve("job-3", "judge", 1)


@pytest.mark.parametrize("value", [-1, True, 2.7, float("inf"), 10**50])
def test_invalid_amounts_do_not_change_available(tmp_path, value):
    ledger = Budget(tmp_path, cap=90)
    with pytest.raises(ValueError):
        ledger.increase(value, "inc")
    with pytest.raises(ValueError):
        ledger.reserve("job", "literature", value)
    assert ledger.summary()["available"] == 90


def test_charge_over_reservation_freezes_new_spend_even_with_room(tmp_path):
    ledger = Budget(tmp_path, cap=1_000_000)
    ledger.reserve("job", "analysis", 10)
    ledger.settle("job", 12)
    resumed = Budget.open(tmp_path)
    with pytest.raises(BudgetExceeded, match="PI review"):
        resumed.reserve("job2", "review", 10)
    resumed.increase(2, "overage")
    ledger.reserve("job2", "review", 10)
    assert resumed.summary()["available"] == 999_980


def test_workspace_recovery_preserves_external_reservations(tmp_path):
    ledger = Budget(tmp_path, cap=300)
    ledger.reserve("external", "review", 130, shared=True)
    ledger.increase(120, "approved")
    resumed = Budget.open(tmp_path)
    resumed.recover()
    assert resumed.summary()["cap"] == 420
    assert resumed.summary()["reserved"] == 130
    assert resumed.summary()["unknown"] == 0
    resumed.recover(include_shared=True)
    assert ledger.summary()["unknown"] == 130
    ledger.settle("external", 110)
    assert resumed.unresolved() == []
    assert resumed.summary()["available"] == 310


def test_simulated_budget_cannot_fund_paid_benchmark(tmp_path):
    Budget(tmp_path, cap=100, simulated=True)
    budget = Budget.open(tmp_path)
    assert budget.simulated
    with pytest.raises(ValueError, match="simulated"):
        Budget(tmp_path, cap=100, simulated=False)
    with pytest.raises(ValueError, match="simulated"):
        taste_budget.Meter(tmp_path, 1, project_budget=budget)


def test_shared_taste_budget_tracks_unknown_and_preserves_original_funding(tmp_path, monkeypatch):
    root = tmp_path / "study"
    root.mkdir()
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    ledger = Budget(tmp_path / "funding", cap=500_000)
    attempts = []

    def respond(self, system, request):
        self.usage.update(requests=1)
        attempts.append(request)
        if request["fail"]:
            raise TimeoutError
        self.usage.update(reported_requests=1, prompt_tokens=100, completion_tokens=10)
        return {"result": "ok"}

    monkeypatch.setattr(taste_budget.ChatDriver, "complete_json", respond)
    meter = taste_budget.Meter(root, 1, project_budget=ledger)
    meter.call("test", "tag", "input", {"fail": False})
    resumed = taste_budget.Meter(root, 1, project_budget=Budget.open(tmp_path / "funding"))
    resumed.call("test", "tag", "input", {"fail": False})
    assert len(attempts) == 1
    assert ledger.summary()["spent"] == 120
    with pytest.raises(TimeoutError):
        resumed.call("test", "tag", "input", {"fail": True})
    unknown, = ledger.unresolved()
    assert unknown["role"] == "taste" and unknown["pending"]
    assert ledger.summary()["unknown"] == unknown["hold"]
    with pytest.raises(ValueError, match="original"):
        taste_budget.Meter(root, 1)
    with pytest.raises(ValueError, match="original"):
        taste_budget.Meter(root, 1, project_budget=Budget(tmp_path / "other", cap=5_000_000))
