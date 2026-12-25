"""Readable, audited study narratives with local evidence links."""

from __future__ import annotations

import html
import json
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit


def _text(value):
    return html.escape(str(value), quote=True)


def _paragraph(label, value):
    return f"<p><b>{_text(label)}:</b> {_text(value)}</p>"


def _items(values):
    return "<ul>" + "".join(f"<li>{_text(value)}</li>" for value in values) + "</ul>"


def _anchor(kind, identifier):
    return quote(f"{kind}-{identifier}", safe=":")


def _references(kind, identifiers):
    return ", ".join(
        f'<a href="#{_anchor(kind, identifier)}">{_text(identifier)}</a>' for identifier in identifiers
    ) or "none recorded"


def _local_link(directory, value, label):
    """Only existing files under this study may become local hyperlinks."""
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        return f"{_text(label)} (unavailable or unsafe)"
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or any(ord(char) < 32 for char in value):
        return f"{_text(label)} (unavailable or unsafe)"
    target = (directory / value).resolve()
    if not target.is_relative_to(directory.resolve()) or not target.is_file():
        return f"{_text(label)} (unavailable or unsafe)"
    return f'<a href="{quote(value, safe="/")}">{_text(label)}</a>'


def _source_url(value):
    try:
        parsed = urlsplit(value)
        safe = (parsed.scheme in {"http", "https"} and parsed.hostname
                and not parsed.username and not parsed.password
                and not any(ord(char) < 32 for char in value))
    except (TypeError, ValueError):
        safe = False
    return f'<a href="{_text(value)}">Source URL</a>' if safe else "Source URL unavailable or unsafe"


def _stage(directory, documents, role, title, content):
    links = " · ".join(_local_link(directory, f"phases/{role}/{name}", label) for name, label in [
        ("request.json", "Request"), ("response.json", "Response"), ("error.txt", "Error record"),
    ] if (directory / f"phases/{role}/{name}").is_file())
    body = content if role in documents else "<p>Not completed or accepted. No validated stage result.</p>"
    if role not in documents and (directory / f"phases/{role}/error.txt").is_file():
        body += "<p>Failed stage attempt retained. Inspect the error record and response below.</p>"
    return f'<section><h2>{_text(title)}</h2>{body}<p class="subtle">{links}</p></section>'


def _overview(state, directory):
    """Keep the verdict and full panel close to the top of a screened study."""
    artifacts = state.get("artifacts", {})
    if "agenda/decision.json" not in artifacts:
        return ""

    def read(name):
        return json.loads((directory / "agenda" / (name + ".json")).read_text(encoding="utf-8"))

    decision, config, cards = read("decision"), read("config"), read("cards")
    links = " · ".join(_local_link(directory, path, label) for path, label in (
        ("manuscript.md", "Working draft"), ("agenda/cards.json", "Proposal cards"),
        ("agenda/decision.json", "Selection record"), ("evidence.json", "Measurements"),
    ) if path in artifacts)
    result = [f'<nav>{links}</nav>']
    for answer in state["documents"].get("synthesis", {}).get("answers", []):
        verdict = _text(answer["verdict"].replace("_", " ").capitalize())
        result.append(f'<aside><span class="eyebrow">Finding · {_text(answer["rq_id"])}</span>'
                      f'<h2>{verdict}</h2><p>{_text(answer["answer"])}</p></aside>')
    result.append('<section><h2>Research agenda</h2>' + _paragraph("Decision", decision["reason"]))
    if not cards:
        return "".join(result) + "</section>"
    if config.get("design_note"):
        result.append(_paragraph("Operator design note", config["design_note"]))
    if config.get("imported_arena"):
        result.append(_paragraph("Imported Arena", "Ranks against four peers. Excerpts are the opening "
                                 "of the first cited summary. Check attribution against the original paper."))
    else:
        result.append(_paragraph("Judges", " / ".join(config["judges"])))
        result.append('<p class="subtle">Separate votes with rotated labels. Repeated use of one model '
                      'cannot establish independent agreement.</p>')
    for card, row in zip(cards, decision["scores"], strict=True):
        label = "Selected" if card["id"] == decision["selected"] else "Deferred"
        expanded = " open" if label == "Selected" else ""
        votes = f' · {row["votes"]}/{len(row["ranks"])} approvals' if "votes" in row else ""
        result.append(f'<details{expanded}><summary>{label} · {_text(row["id"])}{votes}'
                      f' · ranks {_text(row["ranks"])}</summary><h3>{_text(card["question"])}</h3>')
        for key in ("importance", "gap", "mechanism", "alternative", "test", "consequence", "feasibility"):
            result.append(_paragraph(key.capitalize(), card[key]))
        if "novelty" in row:
            result.append(_paragraph("Mean ratings (1–5)", f"Novelty {row['novelty']}, rigor {row['rigor']}, "
                                     f"feasibility {row['feasibility']}"))
            for item in decision.get("conflicts", []):
                if item["rq_id"] == card["id"]:
                    result.append(_paragraph("Disagreement", item["reason"]))
        result.append('<blockquote>' + _text(card["quote"]) + "</blockquote><p>Sources · "
                      + _references("source", card["source_ids"]) + "</p></details>")
    for index in range(1, len(config["judges"]) + 1):
        name = f"judge-{index}"
        vote = read(name + "-response")
        first = read(name + "-request")["cards"][vote["ranking"][0]]
        result.append(f'<details><summary>Judge {index} · objection and next test</summary>'
                      + _paragraph("Top question", first["question"])
                      + _paragraph("Objection", vote["objection"]) + _paragraph("Test", vote["test"])
                      + "</details>")
    return "".join(result) + "</section>"


def render_study_report(study) -> Path:
    """Render accepted reasoning and retained observations; refuse changed evidence."""
    state = study.status()
    audit = study.audit()
    if not audit["ok"]:
        raise ValueError("Cannot report changed evidence: " + "; ".join(audit["errors"]))
    directory = Path(study.directory)
    discovery = "review/discovery/brief.json" in state.get("artifacts", {})
    brief_path = "review/discovery/brief.json" if discovery else "brief.json"
    brief = json.loads((directory / brief_path).read_text(encoding="utf-8"))
    documents = state.get("documents", {})
    sections = []

    questions = documents.get("questions", {})
    candidates = questions.get("candidates", [])
    question_text = "".join(
        f'<article id="{_anchor("rq", item["id"])}"><h3>{_text(item["id"])} · '
        f'{_text(item["question"])}</h3>'
        + _paragraph("Decision", item["decision"]) + _paragraph("Reason", item["reason"])
        + _paragraph("Feasibility", item["feasibility"]) + "</article>" for item in candidates
    )
    if questions and not questions.get("selected_rq_ids"):
        question_text += "<p>No research question was selected. The topic is rejected for this study.</p>"
    sections.append(_stage(directory, documents, "questions", "1. Research questions", question_text))
    sections.append(_stage(directory, documents, "questions", "2. Why these questions matter", "".join(
        _paragraph(item["id"], item["importance"]) for item in candidates
    )))

    literature = documents.get("literature", {})
    literature_text = _paragraph("Recorded coverage decision", literature.get("coverage", "not assessed"))
    literature_text += "<h3>Coverage limits</h3>" + _items(literature.get("coverage_limits", []))
    literature_text += "<h3>Recorded search queries</h3>" + _items(literature.get("search_queries", []))
    for work in literature.get("works", []):
        literature_text += (
            f'<article><h3>{_references("source", [work["source_id"]])} · {_text(work["role"])}</h3>'
            + _paragraph("Method", work["method"]) + _paragraph("Findings", work["findings"])
            + _paragraph("Limitations", work["limitations"])
            + f'<blockquote>{_text(work["quote"])}</blockquote></article>'
        )
    sections.append(_stage(directory, documents, "literature", "3. Literature review", literature_text))

    gap = documents.get("gap", {})
    gap_text = _paragraph("Decision", gap.get("decision", "not assessed"))
    gap_text += _paragraph("Rationale", gap.get("rationale", "not recorded"))
    for item in gap.get("gaps", []):
        gap_text += (
            f'<article id="{_anchor("gap", item["id"])}"><h3>{_text(item["id"])}</h3>'
            + _paragraph("Gap", item["statement"])
            + f'<p>Question: {_references("rq", [item["rq_id"]])} · '
            f'Sources: {_references("source", item["source_ids"])}</p>'
            + _paragraph("Why existing evidence is insufficient", item["insufficiency"])
            + _paragraph("Counterevidence", item["counterevidence"]) + "</article>"
        )
    sections.append(_stage(directory, documents, "gap", "4. Research gap", gap_text))

    hypotheses = documents.get("proposal", {}).get("hypotheses", [])
    sections.append(_stage(directory, documents, "proposal", "5. Expected contributions", "".join(
        _paragraph(item["id"], item["contribution"]) for item in hypotheses
    ) + "<p>These are proposed contributions, not established findings.</p>"))
    hypothesis_text = ""
    for item in hypotheses:
        hypothesis_text += (
            f'<article id="{_anchor("hypothesis", item["id"])}"><h3>{_text(item["id"])}</h3>'
            + _paragraph("Hypothesis", item["statement"]) + _paragraph("Mechanism", item["mechanism"])
            + f'<p>Question: {_references("rq", [item["rq_id"]])} · '
            f'Gap: {_references("gap", [item["gap_id"]])}</p>'
            + "<h4>Assumptions</h4>" + _items(item["assumptions"])
            + "<h4>Alternatives</h4>" + _items(item["alternatives"])
            + _paragraph("Falsification", item["falsification"]) + "</article>"
        )
    sections.append(_stage(directory, documents, "proposal", "6. Hypotheses and mechanisms", hypothesis_text))

    design = documents.get("design", {})
    design_text = ""
    for experiment in design.get("experiments", []):
        design_text += f'<article id="{_anchor("experiment", experiment["id"])}">'
        design_text += f'<h3>{_text(experiment["id"])} · {_text(experiment["purpose"])}</h3>'
        design_text += f'<p>Hypotheses: {_references("hypothesis", experiment["hypothesis_ids"])}</p>'
        for field, label in [("comparison", "Comparison"), ("metric", "Metric"),
                             ("analysis_plan", "Analysis plan"), ("success_rule", "Success rule"),
                             ("failure_rule", "Failure rule"), ("ablation", "Ablation"),
                             ("uncertainty", "Uncertainty")]:
            design_text += _paragraph(label, experiment[field])
        if "task" in experiment:
            prefix = f"experiments/{experiment['id']}/input/"
            design_text += _paragraph("Budget", experiment["task"]["budget"])
            design_text += "<p>" + " · ".join(
                _local_link(directory, prefix + name, label)
                for name, label in (("task.json", "Task"), ("baseline.py", "Baseline"),
                                    ("search_evaluator.py", "Search evaluator"), ("final_evaluator.py", "Final evaluator"))
            ) + "</p>"
        design_text += "<h4>Controls</h4>" + _items(experiment["controls"])
        design_text += "<h4>Confounders</h4>" + _items(experiment["confounders"]) + "</article>"
    design_text += "<h3>Design limitations</h3>" + _items(design.get("limitations", []))
    sections.append(_stage(directory, documents, "design", "7. Experiment design", design_text))

    execution = state.get("execution") or {}
    execution_text = ""
    executed_ids = set()
    for experiment in execution.get("experiments", []):
        identifier = experiment["id"]
        executed_ids.add(identifier)
        execution_text += f'<article><h3>{_text(identifier)} · {_text(experiment["status"])}</h3>'
        execution_text += _paragraph("Final correctness", experiment["final_correct"])
        execution_text += "<p>" + _local_link(directory, f"experiments/{identifier}/run/report.html",
                                               "Child experiment report") + "</p>"
        retained_state = experiment.get("state") or {}
        if retained_state:
            execution_text += "<p>" + _local_link(directory, retained_state.get("path"), "Child state") + "</p>"
            execution_text += _paragraph("State SHA-256", retained_state.get("sha256", "unavailable"))
        observations = experiment.get("observations", [])
        if not observations:
            execution_text += "<p>No finalized observations. Failed or incomplete tests provide no final score.</p>"
        for observation in observations:
            execution_text += (
                f'<div id="{_anchor("evidence", observation["id"])}"><h4>{_text(observation["id"])}</h4>'
                + _paragraph("Candidate", observation["candidate"]) + _paragraph("Seed", observation["seed"])
                + _paragraph("Correct", observation["correct"]) + _paragraph("Score", observation["score"])
                + "<p>" + _local_link(directory, observation["path"], "Final observation") + "</p>"
                + _paragraph("SHA-256", observation["sha256"])
                + _items(f"{key}: {value}" for key, value in observation.get("metrics", {}).items()) + "</div>"
            )
        execution_text += "</article>"
    for planned in design.get("experiments", []):
        if planned["id"] not in executed_ids:
            execution_text += _paragraph(planned["id"], "Planned experiment; execution not completed or recorded.")
    if not execution.get("experiments"):
        execution_text += "<p>No experiment execution evidence.</p>"
    sections.append("<section><h2>Experiment execution and retained evidence</h2>" + execution_text + "</section>")

    synthesis = documents.get("synthesis", {})
    synthesis_text = ""
    for answer in synthesis.get("answers", []):
        synthesis_text += (
            f'<article><h3>{_references("rq", [answer["rq_id"]])} · {_text(answer["verdict"])}</h3>'
            + _paragraph("Answer", answer["answer"])
            + f'<p>Hypotheses: {_references("hypothesis", answer["hypothesis_ids"])}<br>'
            f'Experiments: {_references("experiment", answer["experiment_ids"])}<br>'
            f'Evidence: {_references("evidence", answer["evidence_ids"])}</p>'
            + "<h4>Limitations</h4>" + _items(answer["limitations"])
            + "<h4>Alternative explanations</h4>" + _items(answer["alternative_explanations"]) + "</article>"
        )
    for contribution in synthesis.get("contributions", []):
        synthesis_text += (
            f'<article><h3>Contribution · {_references("hypothesis", [contribution["hypothesis_id"]])}</h3>'
            + _paragraph("Assessment", contribution["status"])
            + _paragraph("Statement", contribution["statement"])
            + f'<p>Evidence: {_references("evidence", contribution["evidence_ids"])}</p></article>'
        )
    synthesis_text += "<h3>Next questions</h3>" + _items(synthesis.get("next_questions", []))
    sections.append(_stage(directory, documents, "synthesis", "8. Answers and contribution assessment", synthesis_text))

    source_text = ""
    for source in brief.get("sources", []):
        source_text += (
            f'<article id="{_anchor("source", source["id"])}"><h3>{_text(source["id"])} · '
            f'{_text(source["title"])}</h3><p>{_source_url(source["url"])} · '
            + _local_link(directory, source["path"], "Retained source text") + "</p>"
            + _paragraph("Published", source.get("published") or "unknown")
            + _paragraph("Accessed", source["accessed"]) + "</article>"
        )
    if discovery:
        provenance = ("Team discovery retained selected passages from accessible article text. "
                      "Partial extractions and model interpretations are recorded in the reading notes. "
                      "Exact quote validation checks supplied text. Coverage and novelty require review. ")
    else:
        provenance = ("The operator or adapter supplies this local corpus and its metadata. Exact quote validation "
                      "checks supplied text; it is not live retrieval, independent date verification, or a complete "
                      "and current bibliography. ")
    sections.append("<section><h2>Source provenance</h2><p>As of " + _text(brief["as_of"]) + ". " + provenance +
                    "A sufficient coverage label records the stage decision only.</p>"
                    + (source_text or "<p>No sources supplied. Literature sufficiency cannot be established.</p>")
                    + "</section>")
    inputs = ([("brief.json", "Initial topic"), ("review/discovery/brief.json", "Study brief"),
               ("review/discovery/context.json", "Reading notes")] if discovery else [("brief.json", "Study brief")])
    links = " · ".join(_local_link(directory, name, label) for name, label in [
        *inputs, ("state.json", "Study state"),
        ("evidence.json", "Execution evidence registry"), ("conclusion.json", "Validated synthesis"),
    ] if (directory / name).is_file())
    report = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_text(state["name"])} — Study evidence</title><style>
:root{{color-scheme:light;--ink:#153c33;--muted:#516c63;--line:#bed0c6;--accent:#176b54}}
*{{box-sizing:border-box}}body{{margin:0;background:#f5f3ec;color:var(--ink);font:16px/1.6 system-ui,sans-serif}}
main{{max-width:1000px;margin:auto;padding:48px 28px}}header{{border-top:6px solid var(--accent);padding-top:24px}}
h1{{font-size:clamp(30px,5vw,48px);line-height:1.15}}h2{{margin-top:40px;font-size:26px}}h3{{font-size:20px}}
h4{{margin-bottom:6px}}article{{padding:12px 0;border-bottom:1px solid var(--line)}}p,li{{overflow-wrap:anywhere}}
a{{color:var(--accent)}}.subtle,footer{{color:var(--muted)}}.note{{background:#e4eee5;padding:18px 22px}}
.eyebrow{{font-size:12px;letter-spacing:.13em;text-transform:uppercase;color:var(--accent)}}
body{{overflow-wrap:anywhere}}nav{{margin:18px 0 26px}}summary{{cursor:pointer;font-weight:600}}
details{{padding:12px 0;border-bottom:1px solid var(--line)}}summary:hover{{color:var(--accent)}}
aside{{background:var(--ink);color:white;padding:24px 28px}}aside .eyebrow{{color:#b9dfc7}}
aside h2{{margin:6px 0}}aside p{{margin-bottom:0}}nav a{{font-weight:600}}
blockquote{{margin-left:0;padding-left:20px;border-left:3px solid var(--line)}}footer{{margin-top:40px}}
</style></head><body><main><header><span class="eyebrow">Agentic Research / study evidence</span>
<h1>{_text(state["name"])}</h1><p>{_text(state["topic"])}</p>
<p><b>Status:</b> {_text(state["status"])} · <b>Driver:</b> {_text(state.get("driver") or "not started")}</p>
<p><b>Study stages charged:</b> {_text(state.get("used", {}).get("agent_calls", 0))} /
{_text(state.get("budget", {}).get("agent_calls", "unknown"))}. Child campaigns have independent budgets.</p></header>
{_overview(state, directory)}
<p class="note">This is an audited record of accepted stage outputs and configured evaluator observations.
Structural validation checks references, coverage of planned tests, and retained artifact identity; it is
not scientific validation. A reported verdict is the synthesis author's interpretation. Inspect limitations,
failed tests, alternative explanations, and source coverage before relying on it.</p>
{_paragraph("Study error", state["error"]) if state.get("error") else ""}
{''.join(sections)}<footer>{links}<p>Local trusted-process prototype. No secure isolation, research quality,
novelty, generalization, model-provider compatibility, token cost, or monetary cost is inferred.</p></footer>
</main></body></html>'''
    destination = directory / "study-report.html"
    destination.write_text(report, encoding="utf-8")
    return destination
