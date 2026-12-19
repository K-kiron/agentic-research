"""Arena tests use a stateless fixture, optionally driving the actual pinned upstream CLI."""

import json
import os
from pathlib import Path

import pytest

from agentic_research import taste_arena as arena


def _story(name):
    return {field: f"Evaluate {name} against a standard comparison for this {field}."
            for field in arena.FIELDS}


def _inputs():
    candidates = [dict(_story(name), source_ids=["SECRET SOURCE"], protocol_id="SECRET PROTOCOL")
                  for name in ("orange", "purple")]
    peers = [{"title": f"Private title {n}", "venue": "TestVenue", "id": f"paper-{n}", "year": 2020,
              "proof": f"https://example.org/{n}", "url": f"https://example.org/{n}", "verified_main": True,
              "match": "Similar classification objective", "abstract": f"A technique with {name}."}
             for n, name in enumerate(("yellow", "violet", "indigo", "silver"))]
    return candidates, peers


def _ask(tag, instructions, data):
    request = instructions + json.dumps(data)
    assert all(private not in request for private in
               ("TestVenue", "Private title", "SECRET SOURCE", "SECRET PROTOCOL", "example.org"))
    if tag.startswith("arena_draft_"):
        word = next(k for k in ("orange", "purple", "yellow", "violet", "indigo", "silver")
                    if k in data["source"])
        return _story(word)
    if tag.startswith("arena_edit_"):
        return {"cards": data["drafts"]}
    if tag.startswith("arena_audit_"):
        return {"issues": [], "fixes": {}}
    assert "_judge_" in tag
    packet = json.JSONDecoder().raw_decode(instructions.split("Current packet:\n", 1)[1])[0]
    labels = list(packet["cards"])
    favored = next((key for key in labels if "orange" in packet["cards"][key]["why"]), None)
    order = sorted(labels, key=lambda key: key != favored)
    return {"phase": "idea", "ticket": packet["ticket"], "order": order,
            "reasons": {k: "Illustrative reason" for k in labels},
            "recognition": "None", "recognized_cards": []}


def test_balance_uses_intact_phrases_only():
    choices = {"D1": {k: ["short", "long enough"] for k in arena.FIELDS},
               "D2": {k: ["long enough", "more long words"] for k in arena.FIELDS}}
    balanced = arena._balance(choices)
    for label in choices:
        for k in arena.FIELDS:
            assert balanced[label][k] in choices[label][k]
    lengths = list(map(arena._length, balanced.values()))
    assert max(lengths) <= 1.15 * min(lengths)
    with pytest.raises(ValueError, match="Unequal"):
        arena._balance({"a": _story("x"), "b": _story("y" * 1000)})


def test_mismatched_script_never_executes(tmp_path):
    script = tmp_path / "untrusted.py"
    script.write_text("raise SystemExit()", encoding="utf-8")
    with pytest.raises(ValueError, match="commit"):
        arena.run_arena(*_inputs(), _ask, tmp_path / "run", script)
    assert not (tmp_path / "run").exists()


def test_verified_peer_required():
    _, peers = _inputs()
    peer = peers[0]
    assert arena._reference(peer)["verified_main"]
    with pytest.raises(ValueError, match="verification"):
        arena._reference(dict(peer, verified_main=False))
    with pytest.raises(ValueError, match="proof"):
        arena._reference(dict(peer, proof="https://hidden@example.org/paper"))


def test_blind_pipeline_and_reentry(tmp_path, monkeypatch):
    """The stand-in emulates only file I/O. The external-CLI test exercises upstream validation."""
    calls = []

    def stub(script, action, *args):
        calls.append(action)
        if action == "shared-check":
            decks = [arena._read(p) for p in args]
            assert decks[0]["cards"][1:] == decks[1]["cards"][1:]
            return '{"ok":true}'
        folder = args[0]
        if action == "prepare":
            folder.mkdir()
            deck = arena._read(args[1])
            orders = [[(i + shift) % 5 for i in range(5)] for shift in range(3)]
            arena._keep(folder / "private.json", {"deck": deck, "orders": orders})
            for n, order in enumerate(orders, 1):
                cards = {k: deck["cards"][i]["text"] for k, i in zip("ABCDE", order, strict=True)}
                arena._keep(folder / f"{n}-idea.json", {"cards": cards, "ticket": "abcd" * 4, "phase": "idea"})
        if action == "prompt":
            return "Current packet:\n" + json.dumps(arena._read(folder / f"{args[1]}-idea.json"))
        if action == "vote":
            arena._keep(folder / f"{args[1]}-idea.vote.json", arena._read(args[2]))
        if action == "report":
            i = int(folder.name[-1])
            return json.dumps({"idea": {"ranking": [{"role": "candidate", "ranks": [i + 1] * 3,
                                                     "mean": i + 1, "place": i + 1, "spread": 0, "reasons": []}],
                                        "agreement": {"kendall_w": 1}, "recognition_summary": {},
                                        "panel": {"diversity": "undisclosed"}}})
        return ""

    script = tmp_path / "test.py"
    script.write_bytes(b"")
    monkeypatch.setattr(arena, "JURY_SHA256", arena.sha256(b"").hexdigest())
    monkeypatch.setattr(arena, "_cli", stub)
    inputs = _inputs()
    folder = tmp_path / "new"
    result = arena.run_arena(*inputs, _ask, folder, script)
    assert result["rank_order"] == [0, 1]
    assert arena.run_arena(*inputs, _ask, folder, script) == result
    assert calls.count("vote") == 6
    packet = folder / "panel-0/1-idea.json"
    changed = dict(arena._read(packet), private_data="untrusted")
    packet.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="public Arena packet"):
        arena.run_arena(*inputs, _ask, folder, script)
    inputs[0][0]["problem"] = "A different question"
    with pytest.raises(ValueError, match="changed"):
        arena.run_arena(*inputs, _ask, folder, script)


@pytest.mark.skipif(not os.getenv("PAPER_IDEA_ARENA_JURY"), reason="optional pinned upstream checkout")
def test_upstream_jury_lifecycle(tmp_path):
    script = Path(os.environ["PAPER_IDEA_ARENA_JURY"])
    result = arena.run_arena(*_inputs(), _ask, tmp_path, script, judge_model="scripted", judge_family="fixture")
    assert result["rows"][0]["ranks"] == [1, 1, 1]
    assert result["rows"][0]["panel"] == "single-model"
    assert len(result["rows"][0]["peer_wins"]) == 4
    for i in (0, 1):
        folder = tmp_path / f"panel-{i}"
        assert len(list(folder.glob("*.vote.json"))) == 3
        assert len({row.index(0) for row in arena._read(folder / "private.json")["orders"]}) == 3
        assert (folder / "tally.json").exists()


def test_audit_preserves_exact_unflagged_fields():
    cards = {"D1": _story("orange"), "D2": _story("purple")}
    result = arena._apply_audit(cards, {"issues": ["cue"], "fixes": {"D2": {"gap": "Changed."}}})
    assert result["D1"] == cards["D1"]
    assert result["D2"] == {**cards["D2"], "gap": "Changed."}
    assert cards["D2"]["gap"] != result["D2"]["gap"]
    with pytest.raises(ValueError, match="Empty"):
        arena._apply_audit(cards, {"issues": ["cue"], "fixes": {"D1": {}}})
