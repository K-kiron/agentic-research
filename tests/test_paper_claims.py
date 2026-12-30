"""An exact paragraph quotation does not establish a second, unsupported assertion."""

from copy import deepcopy
from hashlib import sha256
import json
import re

import pytest
from test_paper_render import article

from agentic_research import paper_claims as audit
from agentic_research.paper_render import render

_FIRST = "The study observed reinforcement"
_SECOND = "and confirmed a masking effect."
_QUOTES = ("Reinforcement increased with repetition.", "Masking was not evaluated in our study.")


def case():
    draft, evidence = article()
    paragraph = dict(text=_FIRST + "  " + _SECOND, refs=["L1A"])
    draft["sections"]["related_work"] = [paragraph]
    body = "📚 Study methods. " + _QUOTES[0] + " Omitted text. " + _QUOTES[1]
    evidence["sources"].append(dict(
        id="L1A", title="A comparison", kind="full text", paper_id="2401.00001", url="",
        sha256=sha256(body.encode()).hexdigest(), excerpt="\n".join(_QUOTES),
        offsets=[body.index(q) for q in _QUOTES], comparison="UNTRUSTED INTERPRETATION"))
    draft["quotes"]["L1A"] = _QUOTES[0]
    return draft, evidence


def answers(batch, second="contradicted"):
    checks = []
    for unit in batch:
        if unit["section"] == "related_work":
            claims = [
                dict(text=_FIRST, verdict="supported", reason="Direct finding.", passages=["L1A.1"]),
                dict(text=_SECOND, verdict=second, reason="Comparison is absent.", passages=["L1A.2"]),
            ]
        else:
            claims = [dict(text=unit["text"], verdict="qualified", reason="Scope of the study.",
                           passages=["P", "R"])]
        checks.append(dict(id=unit["id"], claims=claims))
    return dict(checks=checks)


def test_protocol_and_measurement_links_resolve_the_selected_field():
    draft, evidence = case()
    evidence["plan"]["controls"] = "两组共用同一计分目标。"
    evidence["receipt"]["summary"]["primary"] = {"effect": 0.31}
    batch = audit.units(draft)[:1]
    response = answers(batch)
    response["checks"][0]["claims"][0]["passages"] = ["P.controls", "R.primary"]
    rows = audit.verify(draft, evidence, batch, response)
    control, primary = rows[0]["claims"][0]["links"]
    assert control["quote"] == evidence["plan"]["controls"] and control["ref"] == "P"
    assert json.loads(primary["quote"]) == {"effect": 0.31} and primary["ref"] == "R"
    evidence["plan"]["controls"] = "Different targets"
    with pytest.raises(ValueError):
        audit.validate(draft, evidence, rows)


def test_sampling_constraints_can_be_cited_and_are_bound_to_the_manifest():
    draft, evidence = case()
    evidence["constraints"].append("The incomplete tail is omitted. Blocks may cross documents.")
    batch = audit.units(draft)[:1]
    response = answers(batch)
    response["checks"][0]["claims"][0]["passages"] = ["P.constraint2"]
    rows = audit.verify(draft, evidence, batch, response)
    link, = rows[0]["claims"][0]["links"]
    assert link["quote"] == evidence["constraints"][1] and link["ref"] == "P"
    evidence["constraints"][1] = "All blocks respect document boundaries."
    with pytest.raises(ValueError):
        audit.validate(draft, evidence, rows)


def test_units_include_every_section_and_preserve_offsets_across_identical_sentences():
    draft, _ = article()
    draft["sections"]["abstract"][0]["text"] = "See e.g. item A.  Same? Same? A clause; another."
    draft["sections"]["abstract"].append(dict(text="Final words", refs=["R"]))
    draft["sections"]["related_work"][0]["text"] = "Which Heads Matter? distinguishes two outcomes."
    batch = audit.units(draft)
    assert [u["id"] for u in batch] == [f"U{i+1}" for i in range(len(batch))]
    assert {u["section"] for u in batch} == {"title", *draft["sections"]}
    assert batch[0]["text"] == draft["title"] and batch[0]["paragraph"] == 0
    assert [u["text"] for u in batch[1:7]] == [
        "See e.g. item A.", "Same?", "Same?", "A clause;", "another.", "Final words"]
    assert batch[2]["start"] < batch[3]["start"]
    assert batch[8]["text"] == "Which Heads Matter? distinguishes two outcomes."
    for u in batch[1:]:
        part = draft["sections"][u["section"]][u["paragraph"]-1]
        assert part["text"].startswith(u["text"], u["start"])
        assert u["refs"] == part["refs"]


def test_compound_claims_resolve_distinct_passages_even_when_the_paragraph_quotes_only_one():
    draft, evidence = case()
    batch = audit.units(draft)
    packet = audit.packet(draft, evidence, batch)
    assert "UNTRUSTED INTERPRETATION" not in json.dumps(packet)
    assert "PRIVATE" not in json.dumps(packet)
    assert packet["units"][3]["allowed_passages"] == ["L1A.1", "L1A.2"]
    assert "L1A.1" not in packet["units"][0]["allowed_passages"]
    assert "allowed_passages" not in batch[3]
    assert "U4 cannot cite P or any P.* passage" in packet["instructions"]
    wrong = answers(batch)
    wrong["checks"][3]["claims"][0]["passages"] = ["L1A"]
    with pytest.raises(ValueError, match=r"U4.*L1A\.1, L1A\.2"):
        audit.verify(draft, evidence, batch, wrong)
    assert {p["id"] for p in packet["passages"]} == {
        "P", "R", "S1.1", "L1A.1", "L1A.2", "P.method", "P.controls", "P.parameters", "P.analysis",
        "P.limits", "P.hypothesis", "P.constraint1", "P.direction", "P.metric", "P.unit", "P.samples",
        "P.threshold", "R.primary", "R.sensitivity", "R.rule", "R.agreement", "R.pairs"}
    rows = audit.verify(draft, evidence, batch, answers(batch))
    audit.validate(draft, evidence, rows)
    audit.validate(draft, evidence, rows[:2])
    assert rows[3]["section"] == "related_work"
    first, second = rows[3]["claims"]
    assert first["verdict"] == "supported" and second["verdict"] == "contradicted"
    assert second["start"] == len(_FIRST) + 2
    for i, claim in enumerate((first, second)):
        link, = claim["links"]
        assert link["quote"] == _QUOTES[i] and link["ref"] == "L1A"
        assert link["offset"] == evidence["sources"][-1]["offsets"][i]
        assert link["sha256"] == evidence["sources"][-1]["sha256"]
    for incomplete in (rows, rows[:2], []):
        with pytest.raises(ValueError):
            render(draft, evidence, incomplete)
    answer = answers(batch, "insufficient")
    answer["checks"][3]["claims"][1]["passages"] = []
    assert audit.verify(draft, evidence, batch, answer)[3]["claims"][1]["links"] == []


@pytest.mark.parametrize("bad", [
    {"verdict": "verified"}, {"text": "confirmed a masking effect."}, {"text": "and"},
    {"passages": []}, {"passages": ["S1.1"]}, {"passages": ["P"]}, {"passages": ["L1A.3"]},
    {"passages": ["L1A.1", "L1A.1"]}, {"quote": "An invented quotation."}, {"reason": "two\nlines"},
])
def test_reject_invalid_or_unanchored_claims(bad):
    draft, evidence = case()
    batch = audit.units(draft)
    answer = answers(batch)
    answer["checks"][3]["claims"][1].update(bad)
    with pytest.raises(ValueError):
        audit.verify(draft, evidence, batch, answer)


def test_batch_cannot_omit_duplicate_or_reorder_sentences_or_drop_a_clause():
    draft, evidence = case()
    batch = audit.units(draft)[2:5]
    checks = answers(batch)["checks"]
    for invalid in (checks[:-1], [checks[0]] * 3, checks[::-1]):
        with pytest.raises(ValueError):
            audit.verify(draft, evidence, batch, dict(checks=invalid))
    checks[1]["claims"].pop()
    with pytest.raises(ValueError):
        audit.verify(draft, evidence, batch, dict(checks=checks))


def test_reload_reconstructs_exact_anchors_and_rechecks_bound_inputs():
    draft, evidence = case()
    batch = audit.units(draft)
    rows = audit.verify(draft, evidence, batch, answers(batch))
    for key, value in (("offset", 0), ("quote", _QUOTES[1]), ("sha256", "f"*64), ("paper_id", "2402.00001")):
        changed = deepcopy(rows)
        changed[3]["claims"][0]["links"][0][key] = value
        with pytest.raises(ValueError):
            audit.validate(draft, evidence, changed)
    for key in ("plan", "receipt", "pairs"):
        changed = deepcopy(evidence)
        changed[key] = {}
        if key == "receipt":
            changed[key]["summary"] = {"verdict": evidence["receipt"]["summary"]["verdict"]}
        with pytest.raises(ValueError):
            audit.validate(draft, changed, rows)
    evidence["sources"][-1]["status"] = "partial"
    with pytest.raises(ValueError):
        audit.packet(draft, evidence, batch)


def test_approved_html_and_markdown_expose_exact_support_without_markup_or_private_notes():
    draft, evidence = case()
    text = "and did not evaluate masking."
    draft["sections"]["related_work"][0]["text"] = _FIRST + " " + text
    source = evidence["sources"][-1]
    source["excerpt"] += " <script>doBad()</script>"
    batch = audit.units(draft)
    answer = answers(batch, "supported")
    answer["checks"][3]["claims"][1].update(text=text, reason="INTERNAL EXPLANATION")
    rows = audit.verify(draft, evidence, batch, answer)
    outputs = render(draft, evidence, rows)
    html, md = outputs["paper.html"], outputs["paper.md"]
    old = render(draft, evidence)
    assert "Claim evidence" not in old["paper.html"] and md.startswith(old["paper.md"])
    assert outputs["pairs.svg"] == old["pairs.svg"] and outputs["intervals.svg"] == old["intervals.svg"]
    assert "<title>An experiment</title>" in html
    assert '<details id="claim-U4"><summary>' in html
    assert 'href="#sentence-U4"' in html and 'href="#claim-U4"' in html
    assert "display:none" in html
    assert set(re.findall(r'href="#([^"]+)"', html)) <= set(re.findall(r'id="([^"]+)"', html))
    for content in (html, md):
        assert _QUOTES[1] in content and f'offset {source["offsets"][1]}' in content
        assert "&lt;script&gt;" in content and "<script>" not in content
        assert not any(s in content for s in ("PRIVATE", "INTERNAL EXPLANATION", "UNTRUSTED INTERPRETATION"))
