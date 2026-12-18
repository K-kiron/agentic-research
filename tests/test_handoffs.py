import argparse
import json
from pathlib import Path

import pytest

from agentic_research import handoffs
from agentic_research.study import Study


BRIEF = Path(__file__).parents[1] / "src/agentic_research/fixtures/study-brief.json"


def invoke(*argv):
    parser = argparse.ArgumentParser()
    handoffs.register_handoffs(parser.add_subparsers(dest="command", required=True))
    return handoffs.handle_handoff(parser.parse_args(["handoff", *map(str, argv)]))


def test_spark_requires_current_success_and_keeps_proposal_out_of_literature(tmp_path):
    run = tmp_path / "source"
    card = run / "phase4" / "idea.detail.en.md"
    card.parent.mkdir(parents=True)
    card.write_text("An untested draft.", encoding="utf-8")
    script = tmp_path / "navigator.py"
    output = tmp_path / "copy"
    args = ["ideaspark", "--run", run, "--script", script, "--brief", BRIEF,
            "--accessed", "2026-01-01", "--directory", output]
    with pytest.raises(ValueError, match="--allow-execution"):
        invoke(*args)
    with pytest.raises(ValueError, match="as_of"):
        invoke(*args, "--accessed", "2027-01-01", "--allow-execution")
    for step in ["Return the last candidate as a card marked FAILED VALIDATION", "Return current-version proposal cards"]:
        script.write_text(
            "import sys\nassert sys.argv[1:3] == ['next', '--dir']\n"
            f"print('STATE  : DONE\\nSTEP   : {step}\\nTYPE   : terminal')\n", encoding="utf-8")
        if "FAILED" in step:
            with pytest.raises(ValueError, match="successful"):
                invoke(*args, "--allow-execution")
            assert not output.exists()
    assert invoke(*args, "--allow-execution") == 0
    study = Study.create(output / "brief.json", tmp_path / "study")
    assert "An untested draft." in study.status()["topic"]
    assert len(json.loads((study.directory / "brief.json").read_text(encoding="utf-8"))["sources"]) == 2
    assert (output / card.name).read_bytes() == card.read_bytes()


def arena_files(tmp_path):
    story = {"problem": "Where does a measurement fail?", "gap": "Sampling is sparse.",
             "insight": "Different rates change the decision.", "mechanism": "Compare time scales.",
             "why": "The times matter."}
    card = {"id": "q1", "question": story["problem"], "gap": story["gap"], "consequence": story["insight"],
            "importance": story["why"], "mechanism": story["mechanism"], "quote": "private source quote"}
    cards = tmp_path / "cards.json"
    cards.write_text(json.dumps([card]), encoding="utf-8")
    peers = [{"role": "reference", "title": f"Work {i}", "year": 2024, "venue": "DemoVenue", "verified_main": True,
              "source": f"page {i}", "proof": f"https://example.org/paper/{i}", "match": "same task", "aliases": [],
              "text": {**story, "mechanism": f"Compare time scales {i}."}} for i in range(4)]
    path = tmp_path / "peers.json"
    path.write_text(json.dumps(peers), encoding="utf-8")
    return ["arena", "--cards", cards, "--id", "q1", "--peers", path, "--out", tmp_path / "deck.json"]


def test_arena_export_omits_quotes_and_requires_verified_references(tmp_path):
    args = arena_files(tmp_path)
    with pytest.raises(ValueError, match="verified_published"):
        invoke(*args, "--venue-type", "journal")
    with pytest.raises(ValueError, match="--allow-execution"):
        invoke(*args, "--script", "jury.py")
    assert invoke(*args) == 0
    deck = json.loads(args[-1].read_text(encoding="utf-8"))
    assert deck["mode"] == "idea" and len(deck["cards"]) == 5
    assert deck["cards"][0]["text"]["insight"] == "Different rates change the decision."
    assert "private source quote" not in str(deck)
    with pytest.raises(FileExistsError):
        invoke(*args)
    args[-1].unlink()
    peers = json.loads(args[-3].read_text(encoding="utf-8"))
    peers[0]["proof"] = peers[1]["proof"] + "#same"
    args[-3].write_text(json.dumps(peers), encoding="utf-8")
    with pytest.raises(ValueError, match="unique"):
        invoke(*args)


def test_p_accept_preview_then_explicit_execution(tmp_path, monkeypatch, capsys):
    draft = tmp_path / "draft name.md"
    draft.write_text("Draft manuscript", encoding="utf-8")
    output = tmp_path / "review.md"
    args = ["p-accept", "--draft", draft, "--out", output, "--venue", "ICLR", "--year", "2027"]
    calls = []

    def fake(argv, cwd, timeout):
        calls.append(argv)
        output.write_text("Results", encoding="utf-8")
        output.with_suffix(".json").write_text("{}", encoding="utf-8")
        return {"returncode": 0, "stdout": ""}

    monkeypatch.setattr(handoffs, "run_process", fake)
    assert invoke(*args) == 0 and not calls
    preview = json.loads(capsys.readouterr().out)
    assert preview["executed"] is False
    assert preview["argv"] == ["p-accept", "evaluate", "--candidate", str(draft.resolve()), "--venue", "ICLR",
                               "--year", "2027", "--out", str(output.absolute())]
    assert invoke(*args, "--allow-execution") == 0
    assert calls == [preview["argv"]]
    assert json.loads(capsys.readouterr().out)["executed"] is True
    with pytest.raises(ValueError, match="overwrite"):
        invoke(*args, "--allow-execution")
    assert len(calls) == 1


def test_arena_prepare_requires_all_packets(tmp_path, monkeypatch):
    def fake(argv, cwd, timeout):
        assert argv[-3] == "prepare"
        directory = Path(argv[-2])
        directory.mkdir()
        (directory / "private.json").touch()
        return {"returncode": 0, "stdout": ""}

    monkeypatch.setattr(handoffs, "run_process", fake)
    with pytest.raises(ValueError, match="three packets"):
        invoke(*arena_files(tmp_path), "--script", "jury.py", "--allow-execution")
