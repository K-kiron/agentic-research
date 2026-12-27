"""State transitions and commands survive concurrent writers and reopens."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from agentic_research.workspace_store import ProjectStore


def test_reopen_and_tail_with_cursor(tmp_path):
    store = ProjectStore(tmp_path)
    assert store.snapshot() == {"seq": 0, "events": []}
    first = store.publish("started", "正在阅读", patch={"stage": "reading"}, source="paper")
    assert datetime.fromisoformat(first["at"]).tzinfo is not None
    store.publish("progress", "Another event", patch={"papers": 1})
    reopened = ProjectStore(tmp_path)
    snapshot = reopened.snapshot()
    assert snapshot["seq"] == 2
    assert snapshot["stage"] == "reading" and snapshot["papers"] == 1
    assert reopened.events(0, 1) == [first]
    assert snapshot["events"] == [first, *reopened.events(1)]
    assert reopened.events(2) == []
    for cursor in (True, -1, 3):
        with pytest.raises(ValueError):
            reopened.events(cursor)


def test_concurrent_publication_yields_one_ordered_prefix(tmp_path):
    store = ProjectStore(tmp_path)

    def writer(index):
        store.publish("progress", str(index), patch={"latest": index}, index=index)
        snapshot = store.snapshot()
        assert snapshot["seq"] == snapshot["events"][-1]["seq"]
        assert snapshot["latest"] == snapshot["events"][-1]["index"]

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(writer, range(12)))
    events = store.events(0)
    assert [row["seq"] for row in events] == list(range(1, 13))
    assert {row["index"] for row in events} == set(range(12))


def test_duplicate_retry_before_and_after_reopen(tmp_path):
    store = ProjectStore(tmp_path)
    store.publish("wait", "Choose", patch={"decision": {"id": "d1"}})
    command = {"id": "c1", "decision_id": "d1", "action": "accept"}

    def apply(snapshot, body):
        assert snapshot["decision"]["id"] == body["decision_id"]
        return "accepted", "Selected", {"decision": None}

    with ThreadPoolExecutor(max_workers=4) as executor:
        replies = list(executor.map(lambda _: store.command(command, apply), range(4)))
    assert replies == [{"ok": True, "seq": 2}] * 4
    reopened = ProjectStore(tmp_path)
    assert reopened.command(dict(reversed(list(command.items()))), apply) == replies[0]
    with pytest.raises(ValueError, match="already used"):
        reopened.command(dict(command, action="cancel"), apply)
    with pytest.raises(ValueError, match="no longer current"):
        reopened.command(dict(command, id="c2"), apply)
    assert reopened.snapshot()["decision"] is None
    assert [e["kind"] for e in reopened.events(0)] == ["wait", "accepted"]


def test_two_tabs_with_different_choices_can_only_accept_one(tmp_path):
    store = ProjectStore(tmp_path)
    store.publish("wait", "Choose", patch={"decision": {"id": "v1"}})

    def vote(choice):
        body = {"id": choice, "action": choice, "decision_id": "v1"}
        try:
            store.command(body, lambda *_: ("vote", choice, {"decision": {"id": "v2"}, "choice": choice}))
            return True
        except ValueError as exc:
            assert "no longer current" in str(exc)
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sum(executor.map(vote, ["yes", "no"])) == 1
    snapshot = store.snapshot()
    assert snapshot["seq"] == 2
    assert snapshot["choice"] == snapshot["events"][-1]["action"]


def test_failed_publication_does_not_partially_update_state_or_consume_id(tmp_path):
    store = ProjectStore(tmp_path)
    store.publish("opened", "started", patch={"status": "running"})
    body = {"id": "c", "action": "pause"}
    with pytest.raises(ValueError):
        store.command(body, lambda *_: ("pause", float("nan"), {"status": "paused"}))
    assert store.snapshot()["status"] == "running"
    assert store.command(body, lambda *_: ("pause", "ok", {"status": "paused"}))["seq"] == 2
    with pytest.raises(ValueError):
        store.publish("bad", "oops", patch={"seq": 20})
    assert store.snapshot()["seq"] == 2
