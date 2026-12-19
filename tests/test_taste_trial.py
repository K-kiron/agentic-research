"""Offline regression tests for the real API boundary and the two freeze points."""

from collections import Counter
import json
from pathlib import Path

import pytest

from agentic_research import taste_budget as budget, taste_trial as trial, taste_pilot
from agentic_research.cli import main
from agentic_research.taste_arena import FIELDS


class Driver:
    dispatched = 0

    def __init__(self, **kwargs):
        self.usage = dict(prompt_tokens=0, completion_tokens=0, requests=0, reported_requests=0)

    def complete_json(self, system, payload):
        Driver.dispatched += 1
        self.usage.update(requests=1)
        if "timeout" in payload:
            raise RuntimeError("unknown transport result")
        self.usage.update(prompt_tokens=101, completion_tokens=104, reported_requests=1)
        return {"cards": ["x", "y"]}


def test_cumulative_limits_replay_and_uncertain_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "ChatDriver", Driver)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    Driver.dispatched = 0
    meter = budget.Meter(tmp_path, 0.05)
    args = ("a", "plain_generate", "format", {"b": 1, "a": 2})
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        meter.call(*args)
    assert not meter.log.exists()
    monkeypatch.setenv("OPENAI_API_KEY", "credential-must-not-appear")
    result = meter.call(*args)
    assert sum(meter.spent.values()) == budget.cost(budget.GENERATOR, 101, 104)
    with pytest.raises(RuntimeError, match="unknown transport"):
        meter.call("a", "uncertain", "prompt", {"timeout": 1})
    spent = sum(meter.spent.values())
    assert spent > 20_000
    restart = budget.Meter(tmp_path, 0.03)
    assert restart.call(*args[:3], {"a": 2, "b": 1}) == result
    with pytest.raises(RuntimeError, match="budget"):
        restart.call("b", "new", "prompt", {})
    assert Driver.dispatched == 2
    assert all("credential-must-not-appear" not in path.read_text(encoding="utf-8")
               for path in tmp_path.rglob("*") if path.is_file())
    record = next(tmp_path.glob("calls/*.json"))
    budget.save(record, {**budget.read(record), "answer": {}})
    with pytest.raises(ValueError, match="integrity"):
        restart.call(*args)


def test_reserved_in_flight_prevents_resume(tmp_path):
    (tmp_path / "usage.jsonl").write_text(json.dumps({"id": "id", "micro_usd": 400, "status": "reserved"}))
    with pytest.raises(RuntimeError, match="Unsettled"):
        budget.Meter(tmp_path, 1)


def test_corpus_and_blinding():
    materials = trial.packets()
    assert len(materials) == 18
    assert Counter(p["domain"] for p, _ in materials) == {domain: 3 for domain in trial.DIRECTIONS}
    assert len({p["url"] for task, peers in materials for p in task["sources"] + peers}) == 48
    task, peers = materials[0]
    proposals = [dict.fromkeys(FIELDS, str(i)) | {"protocol_id": "private", "source_ids": "hidden"}
                 for i in range(6)]

    def fake_review(tag, instructions, data, *, model):
        assert set(data) == {"topic", "literature", "cards"}
        assert all(set(c) == set(FIELDS) for c in data["cards"].values())
        assert len(data["literature"]) == 8
        return {"scores": {key: [1 + int(card["why"]) % 5] * 5 for key, card in data["cards"].items()}}

    reviews = trial.review(proposals, task, peers, 1001, fake_review)
    for index in (0, 2):
        a, b = reviews[index:index + 2]
        assert a["order"] == b["order"][::-1]
        assert a["scores"] == b["scores"] == [[i % 5 + 1] * 5 for i in range(6)]


def test_two_freezes_holdout_and_replay(tmp_path, monkeypatch):
    inputs = [trial.packets()[0], trial.packets()[1], trial.packets()[-1]]
    monkeypatch.setattr(trial, "packets", lambda *args: inputs)
    rows = []
    for task, peers in inputs:
        key = task["id"]
        folder = tmp_path / key
        seed = int(budget.fingerprint([trial.PLAN["seed"], key])[:8], 16)
        budget.save(folder / "input.json", {"packet": task, "peers": peers, "seed": seed})
        proposals = [{"protocol_id": p["id"]} for p in task["protocols"]]
        if len(proposals) == 3:
            proposals *= 2
        row = dict(id=key, domain=task["domain"], proposals=proposals, open_ended=task.get("open_ended", False),
                   choices=dict(A=1, B=4, C=2, D=5),
                   reviews=[{"model": "m", "scores": [[3] * 5 for _ in range(6)]} for _ in range(4)],
                   rankings={"direct": [[1, 2, 0], [4, 5, 3]], "arena": [[2, 1, 0], [5, 3, 4]]})
        rows.append(row)
        budget.save(folder / "candidate_set.json", {"hash": budget.fingerprint(proposals)})
        budget.save(folder / "selection.json", row)
    budget.save(tmp_path / "design.json", {"plan": trial.PLAN, "inputs": budget.fingerprint(inputs),
                                          "ids": [r["id"] for r in rows]})
    budget.save(tmp_path / "choices.json", {"blocks": rows, "hash": budget.fingerprint(rows)})
    stages = []

    def run(case, split, protocol_ids=None):
        key = case["id"]
        assert not key.endswith("_open")
        stages.append(split)
        ids = [p["id"] for p in case["protocols"]]
        if split == "pilot":
            assert protocol_ids == [ids[5], ids[3]]
            scores = {ids[5]: 0.4, ids[3]: 0.4 if key == rows[0]["id"] else 0.6}
        else:
            assert budget.read(tmp_path / "nominations.json")["E"] == {rows[0]["id"]: 5, rows[1]["id"]: 3}
            scores = dict.fromkeys(ids, 0.3)
        return {"case_id": key, "split": split, "baseline": 0.32, "scores": scores}

    monkeypatch.setattr(taste_pilot, "run_pilot", run)
    assert trial.finish(tmp_path).is_file()
    assert (tmp_path / "open_summary.md").is_file()
    assert main(["taste-ablation", "--directory", str(tmp_path), "--finish-only"]) == 0
    assert stages == ["pilot", "pilot", "final", "final"]
    assert "E" not in budget.read(tmp_path / "rows.json")[-1]["choices"]
    budget.save(tmp_path / rows[0]["id"] / "selection.json", {})
    with pytest.raises(ValueError, match="frozen record"):
        trial.finish(tmp_path)


def test_paid_path_requires_opt_in(tmp_path):
    assert main(["taste-ablation", "--directory", str(tmp_path), "--max-usd", "2"]) == 1
    assert not list(Path(tmp_path).iterdir())


def test_route_ids_never_reveal_authorship():
    card = dict.fromkeys(FIELDS, "Use route2 to train the model.")
    card.update(problem="Route1: Why?", gap="Compare route3 today", source_ids=["PRIVATE"])
    viewed = trial._anonymous([card], [0])
    assert viewed["A"]["problem"] == "Why?"
    assert viewed["A"]["why"] == "Train the model."
    assert "route" not in json.dumps(viewed).lower()
    assert "PRIVATE" not in json.dumps(viewed)
    assert card["problem"].startswith("Route1")
