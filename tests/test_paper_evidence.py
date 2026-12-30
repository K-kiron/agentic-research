"""Manuscript construction can only reuse verified Study evidence."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from test_analysis_review import archive
from test_experiment_evidence import archived  # noqa: F401
from test_hub_lab import provider  # noqa: F401
from test_isolated_lab import lab  # noqa: F401

from agentic_research import experiment_contract, isolated_lab, isolated_runner
from agentic_research.core import _hash
from agentic_research.paper_evidence import DRAFT_SCHEMA, SECTIONS, build_evidence, check_draft


@pytest.fixture
def store(archived, monkeypatch):  # noqa: F811
    study, state = archived
    monkeypatch.setattr(isolated_runner, "run_program", lambda *_: pytest.fail("No dispatch"))
    return SimpleNamespace(root=study.directory.parent, snapshot=lambda: state)


@pytest.mark.parametrize("mode", ["registered", "retrospective", "original_only"])
def test_project_archive(lab, mode, monkeypatch):  # noqa: F811
    project, log = lab
    if mode != "registered":
        monkeypatch.setattr(isolated_lab.Session, "_plan", staticmethod(experiment_contract.design))
        log["analysis"] = dict(test="paired_bootstrap", unit="one seed", rationale="estimate the mean")
    if mode == "retrospective":
        log["parameters"] = dict(alpha=0.05, bootstrap_resamples=1100)
    archive(project)
    monkeypatch.setattr(isolated_runner, "run_program", lambda *_: pytest.fail("No dispatch"))
    assert build_evidence(project.store)["receipt"]["mode"] == mode
    assert len(log["runs"]) == 2


@pytest.mark.parametrize("lab", ["isolated", "hub"], indirect=True)
@pytest.mark.usefixtures("provider")
def test_bounded_projection(store):
    before = deepcopy(store.snapshot())
    evidence = build_evidence(store)
    assert evidence == build_evidence(store)
    assert store.snapshot() == before
    assert evidence["question"] == "Waiting time?"
    assert evidence["plan"] == before["lab"]["plan"]
    assert evidence["receipt"]["mode"] == "registered"
    assert evidence["pairs"] == [{"baseline": 2, "candidate": 1}] * 8
    assert evidence["sources"][0]["kind"] == "local note"
    assert evidence["sources"][0]["excerpt"] == "queue"
    if evidence["mode"] == "hub":
        model, dataset = evidence["sources"][1:]
        for source in (model, dataset):
            assert source["url"].startswith("https://huggingface.co/")
            assert "f" * 40 in source["excerpt"] and "mit" in source["excerpt"]
        assert dataset["kind"] == "dataset" and model["kind"] == "model"
    payload = json.dumps(evidence)
    for forbidden in ("print(", "stderr", "stdout", "image_id", "provider", str(store.root), '"seeds"'):
        assert forbidden not in payload


def test_source_and_question_integrity(store):
    state = store.snapshot()
    for obj, key in ((state["sources"][0], "title"), (state["sources"][0], "excerpt"),
                     (state["cards"][0], "question"), (state["lab"], "question"),
                     (state["lab"]["result"], "verdict")):
        previous = obj[key]
        obj[key] = "untrusted"
        with pytest.raises(ValueError, match="^Incomplete, unsafe or changed manuscript evidence$"):
            build_evidence(store)
        obj[key] = previous
    (store.root / "study/sources/local.txt").write_text("other", encoding="utf-8")
    with pytest.raises(ValueError):
        build_evidence(store)


@pytest.fixture
def save(store):
    root = store.root / "study"
    manifest = json.loads((root / "state.json").read_bytes())

    def write(path, value):
        file = root / path
        file.parent.mkdir(exist_ok=True, parents=True)
        text = value if isinstance(value, str) else json.dumps(value)
        file.write_text(text, encoding="utf-8", newline="\n")
        manifest["artifacts"][path] = _hash(file)
        (root / "state.json").write_text(json.dumps(manifest), encoding="utf-8")
    return write


def test_abstract_identity_and_sensitive_text(store, save):
    state = store.snapshot()
    root = store.root / "study"
    brief = json.loads((root / "brief.json").read_bytes())
    item = brief["sources"][0]
    sid = "arxiv_2024_12345"
    item.update(id=sid, url="https://arxiv.org/abs/2024.12345", path=f"sources/{sid}.txt")
    text = f"{item['title']}\nAuthors: Test\narXiv:2024.12345 (updated 2025-01-01)\n\nAbstract: queue"
    save("brief.json", brief)
    save(item["path"], text)
    state["sources"][0].update(id=sid, excerpt=text)
    state["cards"][0].update(source_ids=[sid], quote="queue")
    save("review/v1/cards.json", state["cards"])
    selection = json.loads((root / "review/lab/selection.json").read_bytes())
    save("review/lab/selection.json", dict(selection, card=state["cards"][0]))
    assert build_evidence(store)["sources"][0]["kind"] == "arXiv abstract"
    for altered in (text.replace("12345", "12346"), text + " https://example.org/?token=private",
                    text + " C:\\Users\\user\\file.txt", text + " api_key=private"):
        save(item["path"], altered)
        state["sources"][0]["excerpt"] = altered
        with pytest.raises(ValueError, match="^Incomplete, unsafe or changed manuscript evidence$"):
            build_evidence(store)


def test_discovered_excerpts_verified_against_original_article(store, save):
    state = store.snapshot()
    root = store.root / "study"
    brief = json.loads((root / "brief.json").read_bytes())
    item = brief["sources"][0]
    artifact = "review/discovery/v1/r1/article-0.json"
    paper = dict(id="paper", title=item["title"], status="partial", notes=[dict(offset=4, quote="queue")])
    state["discovery"] = dict(papers=[dict(paper, source_id="local", artifact=artifact, text_url=item["url"])])
    save("review/discovery/brief.json", brief)
    save("review/discovery/context.json", dict(papers=dict(local=paper)))
    save(artifact, dict(result=dict(text="the queue", url=item["url"])))
    assert build_evidence(store)["sources"][0]["kind"] == "article excerpts"
    save(artifact, dict(result=dict(text="the change", url=item["url"])))
    with pytest.raises(ValueError):
        build_evidence(store)


def _draft():
    sections = {name: [dict(text="The protocol defines a paired comparison.", refs=["P", "R"])]
                for name in SECTIONS}
    sections["related_work"] = [dict(text="A local note motivates the comparison.", refs=["S1"])]
    return dict(title="Paired comparison", sections=sections, quotes={"S1": "queue"})


def test_author_example_and_corrections_distinguish_nested_fields():
    example = json.loads(DRAFT_SCHEMA.splitlines()[1])
    assert example.keys() == _draft().keys()
    assert tuple(example["sections"]) == SECTIONS
    with pytest.raises(ValueError, match="only three keys"):
        check_draft(dict(_draft(), role="manuscript"), {})
    with pytest.raises(ValueError, match="inside sections: .*related_work"):
        check_draft(dict(_draft(), sections={}), {})
    with pytest.raises(ValueError, match="quotes object"):
        check_draft(dict(_draft(), quotes=[]), {})


def test_draft_requires_citations_and_exact_quotes(store):
    evidence = build_evidence(store)
    evidence["sources"].append(dict(id="S2", kind="model", title="Model", excerpt="Distinct source text."))
    check_draft(_draft(), evidence)
    for change in (
        lambda d: d.update(extra="text"),
        lambda d: d["sections"].pop("limitations"),
        lambda d: d["sections"].update(introduction=[]),
        lambda d: d["sections"]["methods"][0].update(refs=["R"]),
        lambda d: d["sections"]["results"][0].update(refs=["P"]),
        lambda d: d["sections"]["abstract"][0].update(refs=["R", "S9"]),
        lambda d: d["sections"]["discussion"][0].update(refs=["P", "P"]),
        lambda d: d["sections"]["limitations"][0].update(refs=[{}]),
        lambda d: d["sections"]["conclusion"][0].update(refs=[]),
        lambda d: d["sections"]["related_work"][0].update(refs=["S2"]),
        lambda d: d["quotes"].update(S1="other"),
        lambda d: d["quotes"].update(S2="Distinct source"),
        lambda d: d.update(quotes={}),
    ):
        draft = _draft()
        change(draft)
        with pytest.raises(ValueError):
            check_draft(draft, evidence)
    draft = _draft()
    draft["sections"]["methods"][0]["refs"].append("S2")
    for wrong in ("Distinct", "distinct source", "queue", "Distinct   source"):
        draft["quotes"]["S2"] = wrong
        with pytest.raises(ValueError):
            check_draft(draft, evidence)
    draft["quotes"]["S2"] = "Distinct source"
    check_draft(draft, evidence)


def test_screen_narrative_with_known_identifiers(store):
    evidence = build_evidence(store)
    evidence["plan"]["parameters"].update(model="example/pythia-70m", layer_index=2)
    draft = _draft()
    draft["title"] = "Pythia-70M and layer 2"
    row = draft["sections"]["results"][0]
    row["text"] = "The result supports the prediction but does not prove a general mechanism."
    check_draft(draft, evidence)
    for invalid in ("An effect of 0.85", "Exactly 8 pairs", "Sixteen records", "layer 23", "Pythia-700M", "95% confidence",
                    "Result [S1]", "Result (S1)", "See https://example.com", "A <script>", "{TABLE}",
                    "Insert Figure", "A **claim**", "A\nheading", "A statistically significant difference.",
                    "The prediction was not supported.", "The results did not support the hypothesis."):
        row["text"] = invalid
        with pytest.raises(ValueError):
            check_draft(draft, evidence)
    for verdict in ("inconclusive", "not_supported"):
        evidence["receipt"]["summary"]["verdict"] = verdict
        row["text"] = "The result supports our hypothesis."
        with pytest.raises(ValueError):
            check_draft(draft, evidence)
        row["text"] = "The measurements did not support a general claim and cannot demonstrate causality."
        check_draft(draft, evidence)
