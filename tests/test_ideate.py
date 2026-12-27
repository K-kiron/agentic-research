"""Exercise real proposal generation, metering and Study import without any network calls."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from agentic_research import ideate
from agentic_research.cli import main
from agentic_research.study import Study
from agentic_research.taste_budget import ChatDriver, read, save


@pytest.fixture
def args(tmp_path, monkeypatch):
    parser = argparse.ArgumentParser()
    ideate.register_ideate(parser.add_subparsers())
    jury = tmp_path / "jury.py"
    jury.write_bytes(b"# fixture")
    if not os.getenv("PAPER_IDEA_ARENA_JURY"):
        monkeypatch.setattr(ideate, "JURY_SHA256", sha256(jury.read_bytes()).hexdigest())
    else:
        jury = Path(os.environ["PAPER_IDEA_ARENA_JURY"])
    corpus = tmp_path / "corpus.json"
    data = read(Path(ideate.__file__).parent / "fixtures/taste_corpus/label_noise.json")
    data["sources"][0]["secret"] = "unused-metadata"
    save(corpus, data)
    monkeypatch.setenv("OPENAI_API_KEY", "scripted-fake")
    monkeypatch.setattr(ChatDriver, "_connect", lambda *_: pytest.fail("unexpected network call"))
    return parser.parse_args(["ideate", "--topic", "Which noisy labels might be useful?",
                              "--corpus", str(corpus), "--jury", str(jury), "--allow-api",
                              "--directory", str(tmp_path / "ideas"), "--max-usd", "1"])


def _responses(self, system, data):
    self.usage.update(requests=1, reported_requests=1, prompt_tokens=100, completion_tokens=100)
    if data.get("open_ended"):
        assert "unused-metadata" not in json.dumps(data) and "Fast Rates" not in json.dumps(data)
        assert all(p["description"] == "" for p in data["protocols"])
        ids = [s["id"] for s in data["sources"]]
        routes = [p["id"] for p in data["protocols"]]
        if "Read every source" in system:
            return {"papers": [dict(source_id=k, relevance="core", patterns=[], finding="a", residue="b")
                               for k in ids]}
        if "What bottlenecks" in system:
            return {"gaps": [dict(bottleneck=p, stakes="a", alternative="b", source_ids=ids) for p in routes]}
        if "For each gap" in system:
            return {"drafts": [dict(protocol_id=p, pattern="controlled_diagnostic_design", tactic="C02",
                                    source_ids=ids, reason="a", claim="b", mechanism="c", naive="d", falsifier="e")
                               for p in routes]}
        if "prior-art reviewer" in system:
            return {"checks": [dict(protocol_id=p, matches=dict.fromkeys(ids, "000?"), delta="a") for p in routes]}
        if "Independently challenge" in system:
            return {"reviews": [dict(protocol_id=p, problem="a", method="b", fit="c", naive_check="d", change="e")
                                for p in routes]}
        if "Inspect the revised" in system:
            return {"checks": [dict(protocol_id=p, status="ok", reason="a") for p in routes]}
        assert "Address the specific findings" in system
        phrase = "Compare both methods against a fixed control on noisy data by measuring average error on fresh samples."
        return {"cards": [dict(dict.fromkeys(ideate.FIELDS, phrase), protocol_id=p, source_ids=[ids[i]])
                          for i, p in enumerate(routes)]}
    if "source" in data:
        return dict.fromkeys(ideate.FIELDS, "Test a proposed idea on noisy labels.")
    if "drafts" in data:
        return {"cards": {label: {k: f"Compare {color} with a matched baseline for the {k}."
                                  for k in ideate.FIELDS}
                          for label, color in zip(data["drafts"], ["orange", "purple", "violet", "indigo",
                                                                   "yellow", "silver", "auburn"], strict=True)}}
    if "cards" in data:
        return {"issues": [], "fixes": {}}
    ballot = json.JSONDecoder().raw_decode(system.split("Current packet:\n", 1)[1])[0]
    return {"phase": "idea", "ticket": ballot["ticket"], "order": list(ballot["cards"]),
            "reasons": dict.fromkeys(ballot["cards"], "Matched comparisons"), "recognition": "None",
            "recognized_cards": []}


def _arena(cards, peers, ask, directory, jury, **kwargs):
    assert len(peers) == 4 and len(cards) == 3
    assert kwargs["judge_model"] == ideate.GENERATOR
    result = {"rows": [{"ranks": [k] * 3, "mean_rank": k} for k in (3, 1, 2)], "rank_order": [1, 2, 0]}
    save(directory / "result.json", result)
    return result


def test_study_handoff_and_clean_resume(args, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(ChatDriver, "complete_json", _responses)
    monkeypatch.setattr(ideate, "run_arena", _arena)
    root = args.directory
    assert ideate.handle_ideate(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["selected"] == "route2" and 0 < result["metered_usd"] <= args.max_usd
    brief = read(root / "brief.json")
    assert [s["id"] for s in brief["sources"]] == ["S2"]
    assert brief["budget"]["agent_calls"] == 6
    summary = (root / brief["sources"][0]["path"]).read_text()
    assert "paraphrased" in summary and read(args.corpus)["sources"][1]["abstract"] in summary
    assert Study.create(root / "brief.json", tmp_path / "study").audit()["ok"]
    report = (root / "winner.md").read_bytes()
    assert b"S2.txt" in report and b"Fast Rates" not in report
    original = (root / "usage.jsonl").read_bytes()
    monkeypatch.delenv("OPENAI_API_KEY")
    assert ideate.handle_ideate(args) == 0
    assert (root / "usage.jsonl").read_bytes() == original
    assert (root / "winner.md").read_bytes() == report
    args.topic = "Different input"
    with pytest.raises(ValueError, match="Changed"):
        ideate.handle_ideate(args)


def test_resume_between_generation_and_jury(args, monkeypatch):
    def interrupt(*a, **kw):
        raise RuntimeError("interrupt")

    monkeypatch.setattr(ChatDriver, "complete_json", _responses)
    monkeypatch.setattr(ideate, "run_arena", interrupt)
    with pytest.raises(RuntimeError, match="interrupt"):
        ideate.handle_ideate(args)
    monkeypatch.setattr(ideate, "generate_spark", lambda *_: pytest.fail("duplicate generation"))
    monkeypatch.setattr(ideate, "run_arena", _arena)
    assert ideate.handle_ideate(args) == 0
    path = args.directory / "proposals.json"
    cards = read(path)
    cards["cards"][0]["source_ids"] = ["P1"]
    save(path, cards)
    with pytest.raises(ValueError, match="Changed proposals"):
        ideate.handle_ideate(args)
    cards["hash"] = ideate.fingerprint(cards["cards"])
    save(path, cards)
    with pytest.raises(ValueError, match="only generation sources"):
        ideate.handle_ideate(args)


def test_workspace_carries_approved_idea_into_study_without_a_second_jury(args, tmp_path, monkeypatch):
    from agentic_research.workspace import Project
    from agentic_research.workspace_decisions import transition
    from agentic_research.study_report import render_study_report

    def distinct(self, system, data):
        result = _responses(self, system, data)
        if isinstance(result.get("cards"), list):
            for i, card in enumerate(result["cards"]):
                card["insight"] += f" Test intervention {i + 1}."
        return result

    monkeypatch.setattr(ChatDriver, "complete_json", distinct)
    monkeypatch.setattr(ideate, "run_arena", _arena)
    assert ideate.handle_ideate(args) == 0
    models = dict(default="local", profiles={"local": dict(
        provider="compatible", model="mock", base_url="http://127.0.0.1:11434/v1",
        input_per_million=0, output_per_million=0, max_output_tokens=512)})
    root = tmp_path / "workspace"
    project = Project(root, ideas=args.directory, models=models, cap=1_000_000)
    state = project.store.snapshot()
    assert state["suggested"] == "route2" and not state["ballots"]
    project.store.command(dict(id="pick", action="select", choice="route3",
                               decision_id=state["decision"]["id"]), transition)
    project = Project(root, models=models)
    study = project.study.plan(project, stages=1)
    assert study["documents"]["questions"]["selected_rq_ids"] == ["route3"]
    assert study["agenda_calls"] == project.budget.summary()["requests"] == 0
    assert read(root / "study/agenda/arena.json") == read(args.directory / "arena/result.json")
    html = render_study_report(project.study).read_text(encoding="utf8")
    assert "Imported Arena" in html and "Test intervention 3" in html and "/3 approvals" not in html


def test_command_refuses_concurrent_owner(args, capsys):
    args.directory.mkdir()
    with ideate._lock(args.directory):
        assert main(["ideate", "--topic", args.topic, "--corpus", str(args.corpus),
                     "--jury", str(args.jury), "--directory", str(args.directory),
                     "--allow-api", "--max-usd", "1"]) == 1
    assert "Another process" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["reused", "unverified", "path", "jury", "authorization", "budget", "key"])
def test_fail_before_dispatch(args, monkeypatch, bad, tmp_path):
    data = read(args.corpus)
    if bad == "reused":
        data["peers"][0]["url"] = data["peers"][0]["proof"] = data["sources"][0]["url"]
    elif bad == "unverified":
        data["peers"][0]["verified_main"] = False
    elif bad == "path":
        data["sources"][1]["id"] = "../bad"
    elif bad == "jury":
        args.jury = tmp_path / "unsafe.py"
        args.jury.write_bytes(b"raise SystemExit()")
    elif bad == "authorization":
        args.allow_api = False
    elif bad == "budget":
        args.max_usd = 0.0001
    else:
        monkeypatch.delenv("OPENAI_API_KEY")
    save(args.corpus, data)
    with pytest.raises((ValueError, RuntimeError)):
        ideate.handle_ideate(args)
    assert not (args.directory / "usage.jsonl").exists()


@pytest.mark.skipif(not os.getenv("PAPER_IDEA_ARENA_JURY"), reason="optional pinned upstream checkout")
def test_end_to_end_native_jury(args, monkeypatch):
    monkeypatch.setattr(ChatDriver, "complete_json", _responses)
    assert ideate.handle_ideate(args) == 0
    assert len(list((args.directory / "arena").glob("panel-*/*.vote.json"))) == 9
    monkeypatch.delenv("OPENAI_API_KEY")
    assert ideate.handle_ideate(args) == 0
