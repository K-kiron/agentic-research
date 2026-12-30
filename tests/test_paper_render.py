"""The article and both plots are reproducible views of retained paired scores."""

from copy import deepcopy
import json
import re
from xml.etree import ElementTree

import pytest

from agentic_research.experiment_contract import score
from agentic_research.paper_render import render


def article(method="paired_bootstrap", *, mode="registered", pairs=None, threshold=0):
    values = pairs or [(i+1, i) for i in range(8)]
    plan = dict(hypothesis="H", method="M", controls="C", limits="L", metric="time", unit="s",
                direction="lower", threshold=threshold, samples=len(values), parameters={})
    if method:
        spec = dict(test=method, rationale="Independent records", unit="One passage")
        if mode != "original_only":
            check = dict(test=method, alpha=0.01)
            spec.update(alpha=0.05, sensitivity=check, rule="require_agreement")
            if method == "paired_bootstrap":
                spec.update(resamples=2000, seed=42)
                check.update(resamples=10000, seed=42, alpha=0.05)
        plan["analysis"] = spec
    rows = [dict(baseline=a, candidate=b) for a, b in values]
    observed = [dict(row, seed=i) for i, row in enumerate(rows)]
    summary = score(json.dumps(dict(observations=observed)), plan, list(range(len(rows))), final=True)
    receipt = dict(mode=mode, summary=summary, protocol_sha256="f"*64, observations_sha256="3"*64)
    if mode == "retrospective":
        for key in ("alpha", "sensitivity", "resamples", "seed", "rule"):
            del plan["analysis"][key]
    evidence = dict(question="Question", plan=plan, receipt=receipt, pairs=rows,
                    sources=[dict(id="S1", kind="local note", title="Source note", excerpt="Valid excerpt. PRIVATE",
                                  url="https://example.org/item(1)?a=2&b=3"),
                             dict(id="S2", kind="dataset", title="Public records", excerpt="Revision A.", url="")],
                    constraints=["Records may be correlated."], code="PRIVATE", inputs=["PRIVATE"])
    sections = {name: [dict(text="A statement.", refs=["S1", "P", "R"])] for name in (
        "abstract", "introduction", "related_work", "methods", "results", "discussion", "limitations", "conclusion")}
    return dict(title="An experiment", sections=sections, quotes={"S1": "Valid excerpt."}), evidence


def test_article_is_deterministic_and_uses_registered_values_in_both_formats():
    draft, evidence = article()
    before = deepcopy((draft, evidence))
    files = render(draft, evidence)
    assert files == render(draft, evidence) and (draft, evidence) == before
    assert set(files) == {"paper.html", "paper.md", "pairs.svg", "intervals.svg"}
    html = files["paper.html"]
    assert "@media print" in html and "<script" not in html
    for ref in ("S1", "P", "R"):
        assert f'href="#ref-{ref}"' in html and f'id="ref-{ref}"' in html
    assert "item%281%29?a=2&amp;b=3" in html
    for name in ("paper.html", "paper.md"):
        content = files[name]
        assert "PRIVATE" not in content
        for expected in ("Valid excerpt.", "Revision A.", "One passage", "Records may be correlated.",
                         "2,000 draws", "10,000 draws", "8 held-out pairs", "baseline minus candidate",
                         "f"*64, "3"*64, "Table 1", "Figure 1", "Figure 2", "Overall assessment"):
            assert expected in content
    for name in ("pairs.svg", "intervals.svg"):
        assert files[name] in html and f"]({name})" in files["paper.md"]
        assert ElementTree.fromstring(files[name]).attrib["role"] == "img"


@pytest.mark.parametrize("method", ["sign", "mcnemar"])
def test_exact_tests_distinguish_ties_disagreement_and_win_probability(method):
    draft, evidence = article(method, pairs=[(1, 0)] * 6 + [(0, 0)] * 2)
    files = render(draft, evidence)
    html = files["paper.html"]
    assert "won 6, lost 0 and tied 2" in html
    assert "0.03125" in html and "99%" in html and "95%" in html
    assert "Overall assessment of the target — inconclusive." in html
    assert "Conditional win probability" in files["intervals.svg"]
    tied = render(*article(method, pairs=[(1, 1)] * 8))
    assert "Interval undefined" in tied["intervals.svg"]
    assert "All pairs tied" in tied["paper.md"]


def test_settings_do_not_relabel_retrospective_draws():
    draft, evidence = article(mode="retrospective")
    evidence["plan"]["parameters"] = dict(segment_tokens=64, bootstrap_resamples=10000, alpha=0.05)
    html = render(draft, evidence)["paper.html"]
    assert "segment_tokens = 64" in html and "bootstrap_resamples" not in html


def test_original_and_retrospective_reports_never_invent_registration():
    for method in (None, "paired_t"):
        files = render(*article(method, mode="original_only"))
        assert "10,000 draws" not in files["paper.html"]
        assert "Sensitivity" not in files["intervals.svg"]
        if method == "paired_t":
            assert "undefined" in files["paper.md"]
    files = render(*article(mode="retrospective"))
    assert "reconstructed retrospectively" in files["paper.md"]
    assert "registered before measurement" not in files["paper.html"]


def test_estimates_just_below_a_threshold_do_not_round_to_a_match():
    draft, evidence = article(pairs=[(0.99999999, 0)] * 8, threshold=1)
    evidence["plan"]["unit"] = "mV"
    files = render(draft, evidence)
    assert "Mean paired difference (mV)" in files["intervals.svg"]
    for key in ("paper.html", "paper.md"):
        assert "0.99999999 mV" in files[key] and "threshold of 1" in files[key]
        assert "Overall assessment of the target — not supported." in files[key]


def test_signed_contrasts_do_not_imply_improved_performance_and_old_files_still_replay():
    from agentic_research.paper_workflow import PaperDesk, _hashes

    draft, evidence = article(pairs=[(-0.001, -0.003)] * 8)
    current = render(draft, evidence)
    assert "mean paired difference" in current["paper.md"]
    assert "improvement" not in current["paper.html"].lower()
    original = render(draft, evidence, legacy=True)
    assert "Mean improvement (s)" in original["intervals.svg"]
    old = dict(draft=draft, files=_hashes(original))
    assert PaperDesk._render(old, evidence) == original


def test_figures_scale_to_large_mixed_values_and_reject_missing_pairs():
    draft, evidence = article("paired_t", pairs=[(1e100, -1e100), (-1e100, 1e100)] * 32)
    files = render(draft, evidence)
    assert files["pairs.svg"].count("<path ") == files["pairs.svg"].count("<circle ") == 32
    for name in ("pairs.svg", "intervals.svg"):
        ElementTree.fromstring(files[name])
        assert not re.search(r"\b(nan|inf)\b", files[name], re.I)
    evidence["pairs"].pop()
    with pytest.raises(ValueError):
        render(draft, evidence)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///secret.txt", "https://secret@host/path",
                                 "https://bad/\n# injected", "http://[invalid"])
def test_references_and_text_cannot_embed_active_content(url):
    draft, evidence = article("paired_t")
    payload = '</p><script>alert("unsafe")</script>\n# injected ![x](javascript:bad)'
    draft["title"] = draft["quotes"]["S1"] = draft["sections"]["methods"][0]["text"] = payload
    evidence["sources"][0].update(title=payload, url=url)
    evidence["plan"]["unit"] = "<path/>"
    files = render(draft, evidence)
    for content in files.values():
        assert "<script" not in content and "<path/>" not in content
        assert url not in content
    assert "![x](" not in files["paper.md"] and "\n# injected" not in files["paper.md"]
