"""Exercise explicit model selection and shared team ceilings without provider calls."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import io
import json
import sqlite3
from unittest.mock import Mock

import pytest

from agentic_research import llm
from agentic_research.budget import Budget, BudgetExceeded
from agentic_research.model_router import ModelRouter


def member(mid="m1", **updates):
    return {"id": mid, "role": "author", "name": "Researcher", "profile": "a", "lens": "novelty",
            "strategy": "Look for contrary evidence.", "avatar": 1, "limit": 100_000, **updates}


@pytest.mark.parametrize("same_member,expected,ceiling", [(True, 2, "member"), (False, 4, "group")])
def test_workers_share_member_and_group_ceilings(tmp_path, same_member, expected, ceiling):
    ledger = Budget(tmp_path, cap=1000, simulated=True)
    workers = [Budget.open(tmp_path) for _ in range(10)]

    def reserve(index):
        agent = member("one" if same_member else f"m{index}", limit=20)
        try:
            workers[index].reserve(str(index), "agenda", 10, member=agent, group_limit=40, version=1)
        except BudgetExceeded as exc:
            assert ceiling in str(exc) and not exc.increasable
            return False
        return True

    with ThreadPoolExecutor(max_workers=len(workers)) as pool:
        assert sum(pool.map(reserve, range(len(workers)))) == expected
    assert ledger.summary()["reserved"] == expected * 10
    assert sum(row["reserved"] for row in ledger.members()) == expected * 10
    assert len(ledger.receipts()) == expected


def test_identity_and_usage_survive_revision_restart_and_reconciliation(tmp_path):
    ledger = Budget(tmp_path, cap=200)
    ledger.reserve("legacy", "review", 5)
    ledger.settle("legacy", 3)
    agent = member(limit=45)
    ledger.reserve("draft", "agenda", 40, member=agent, group_limit=60, version=1)
    resumed = Budget.open(tmp_path)
    resumed.recover()
    assert resumed.members() == [dict(member_id="m1", group_name="author", requests=1, spent=0,
                                      tokens=0, reserved=0, unknown=40)]
    with pytest.raises(BudgetExceeded, match="Unresolved"):
        resumed.reserve("retry", "agenda", 5, member=member("other"), group_limit=60, version=2)
    resumed.settle("draft", 25, tokens=8)
    updated = {**agent, "name": "Renamed", "profile": "b"}
    with pytest.raises(BudgetExceeded, match="member"):
        resumed.reserve("different-stage", "proposal", 21, member=updated, group_limit=60, version=2)
    with pytest.raises(ValueError, match="different group"):
        resumed.reserve("move", "judge", 5, member={**updated, "role": "judge"}, group_limit=60, version=2)
    resumed.reserve("revision", "proposal", 20, member=updated, group_limit=60, version=2)
    with pytest.raises(BudgetExceeded, match="group"):
        ledger.reserve("peer", "agenda", 16, member=member("peer"), group_limit=60, version=2)
    assert ledger.members() == [dict(member_id="m1", group_name="author", requests=2, spent=25,
                                    tokens=8, reserved=20, unknown=0)]
    revision, draft, legacy = ledger.receipts()
    assert revision["member_id"] == draft["member_id"] == "m1"
    assert (revision["version"], draft["version"]) == (2, 1)
    assert "member_id" not in legacy and "version" not in legacy
    assert ledger.summary()["spent"] == 28


def test_team_is_subject_to_role_project_and_holdback_limits(tmp_path):
    ledger = Budget(tmp_path, cap=100, holdback=30)
    args = dict(member=member(), group_limit=200, version=1, role_limit=60)
    ledger.reserve("first", "agenda", 50, **args)
    with pytest.raises(BudgetExceeded, match="role"):
        ledger.reserve("second", "agenda", 11, **{**args, "member": member("m2")})
    with pytest.raises(BudgetExceeded, match="project"):
        ledger.reserve("too-much", "proposal", 21, **args)
    ledger.reserve("write", "synthesis", 50, final=True, member=member("m3", role="writer"),
                   group_limit=50, version=1)
    assert ledger.summary()["reserved"] == 100


def test_snapshot_cannot_mix_a_hold_and_a_later_settlement(tmp_path, monkeypatch):
    ledger = Budget(tmp_path, cap=200)
    ledger.reserve("draft", "agenda", 40, member=member(), group_limit=60, version=1)
    # WAL permits another connection to commit while the snapshot is being assembled.
    with closing(sqlite3.connect(ledger.path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
    summary = ledger._summary

    def settle_after_totals(db):
        totals = summary(db)
        ledger.settle("draft", 24, tokens=12)
        return totals

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "_summary", settle_after_totals)
        before = ledger.snapshot(team=True)
    after = ledger.snapshot(team=True)
    assert before["reserved"] == before["members"][0]["reserved"] == before["breakdown"][0]["reserved"] == 40
    assert before["receipts"][0]["status"] == "reserved"
    assert after["spent"] == after["members"][0]["spent"] == after["breakdown"][0]["spent"] == 24
    assert after["receipts"][0]["status"] == "settled"
    assert "members" not in ledger.snapshot()


@pytest.mark.parametrize("invalid", [
    {"member": None}, {"member": member(id="")}, {"member": member(role=" ")},
    {"member": member(limit=True)}, {"group_limit": None}, {"group_limit": -1}, {"version": 0},
    {"version": True}, {"version": 1.5},
])
def test_partial_attribution_is_rejected_before_booking(tmp_path, invalid):
    ledger = Budget(tmp_path, cap=100)
    args = {"member": member(), "group_limit": 80, "version": 1, **invalid}
    with pytest.raises(ValueError):
        ledger.reserve("bad", "agenda", 10, **args)
    assert ledger.members() == ledger.receipts() == []


def test_explicit_member_routes_ignore_unrelated_defaults_and_never_fall_back(tmp_path, monkeypatch):
    profiles = {k: dict(provider="compatible", model=f"model-{k}", api_key_env=f"KEY_{k}",
                        base_url=f"https://{k}.example/v1", input_per_million=1,
                        output_per_million=5, max_output_tokens=500) for k in ("a", "b", "unused")}
    for name in ("a", "b"):
        monkeypatch.setenv(f"KEY_{name}", f"synthetic-{name}")
    monkeypatch.delenv("KEY_unused", raising=False)
    events = []
    ledger = Budget(tmp_path, cap=500_000)
    router = ModelRouter({"profiles": profiles, "default": "unused"}, ledger,
                         lambda kind, message, **fields: events.append((kind, fields)))
    assert router.public_profiles() == [dict(id=k, provider="compatible", model=f"model-{k}") for k in profiles]
    authors = [member(name, profile=name) for name in ("a", "b")]
    transport = Mock()
    monkeypatch.setattr(llm, "HTTPSConnection", transport)
    router.preflight_members(authors)
    with pytest.raises(ValueError, match="profile unused"):
        router.preflight_members([*authors, member(profile="unused")])
    for profile in (None, "missing", "unused"):
        with pytest.raises(ValueError, match="profile"):
            router.respond_member("agenda", {"instructions": "Draft."}, member(profile=profile),
                                  version=1, group_limit=250_000)
    with pytest.raises(BudgetExceeded, match="request limit"):
        router.respond_member("agenda", {"instructions": "Draft."}, authors[0], version=1,
                              group_limit=250_000, max_micros=1)
    transport.assert_not_called()
    assert ledger.summary()["requests"] == 0
    for author in authors:
        name = author["profile"]
        reply = io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}],
                                      "usage": {"prompt_tokens": 10, "completion_tokens": 3}}).encode())
        reply.status = 200
        transport.return_value.getresponse.return_value = reply
        router.respond_member("agenda", {"instructions": "Draft."}, author, version=2, group_limit=250_000)
        transport.assert_called_with(f"{name}.example", None, timeout=120)
        request = transport.return_value.request.call_args.kwargs
        assert request["headers"]["Authorization"] == f"Bearer synthetic-{name}"
        assert json.loads(request["body"])["model"] == f"model-{name}"
        assert events[-1][0] == "budget.settled"
        assert all(e["member_id"] == name and e["version"] == 2 for _, e in events[-2:])
    assert [row["spent"] for row in ledger.members()] == [25, 25]
    assert ledger.summary()["spent"] == 50
    assert "synthetic-" not in str(events) and b"synthetic-" not in ledger.path.read_bytes()
