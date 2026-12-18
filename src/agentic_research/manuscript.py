"""Build a Markdown working draft from accepted study records, without model calls."""

from decimal import Decimal
from html import escape
import re
from urllib.parse import quote

from .core import _load
from .research_contracts import validate_brief, validate_stage


def _prose(value):
    """Keep generated text on one line and escape Markdown syntax and raw HTML."""
    plain = escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\`*_{}\[\]~|#!$])", r"\\\1", plain)


def _results(study, experiment, record):
    eid = experiment["id"]
    run = _load(study.directory / record["state"]["path"])
    selection = (run.get("final") or {}).get("selection")
    lines = [f"### {eid} · {_prose(record['status'])}"]
    if selection:
        cycle = selection["cycle"]
        strategy = "the original baseline"
        if cycle:
            idea = next(c["idea"] for c in run["cycles"] if c["id"] == cycle)
            strategy = f"{_prose(idea['title'])} (cycle {cycle})"
        lines.append(f"The frozen selection was {strategy}.")
    omitted = [str(c["id"]) for c in run["cycles"] if not c["promoted"]]
    if omitted:
        lines.append(f"Search cycles {', '.join(omitted)} did not advance. "
                     f"[Inspect search history]({quote(record['state']['path'])}).")

    if not record["final_correct"]:
        lines.append("The final comparison was incomplete or invalid. No effect is estimated.")
        for item in record["observations"]:
            label = "passed" if item["correct"] else "failed"
            lines.append(f"[{item['id']}]({quote(item['path'])}) {label} the evaluator check.")
        return lines

    # validate_stage has checked that each expected pair exists exactly once.
    pairs = {(item["candidate"], item["seed"]): item for item in record["observations"]}
    direction = "Higher" if experiment["task"]["direction"] == "maximize" else "Lower"
    lines.append(f"{direction} scores are preferred. Change is the selected score minus the baseline "
                 "score on the same final seed. Each score links to its full measurement.")
    table = ["| Final seed | Baseline score | Selected score | Change |", "| ---: | ---: | ---: | ---: |"]
    for seed in experiment["task"]["final_seeds"]:
        base, chosen = pairs["baseline", seed], pairs["selected", seed]
        change = Decimal(str(chosen["score"])) - Decimal(str(base["score"]))
        table.append(f"| {seed} | [{base['score']:.8g}]({quote(base['path'])}) | "
                     f"[{chosen['score']:.8g}]({quote(chosen['path'])}) | {change:+.8g} |")
    lines.append("\n".join(table))
    return lines


def manuscript_text(study) -> str:
    """Return a deterministic review draft. Callers control where to save it."""
    audit = study.audit()
    if not audit["ok"]:
        raise ValueError("Cannot draft from changed evidence: " + "; ".join(audit["errors"]))
    state = study.status()
    if state["status"] != "complete":
        raise ValueError("A completed study is required for a manuscript")
    documents = state["documents"]
    synthesis = validate_stage("synthesis", documents["synthesis"], documents, {}, state["execution"])
    brief = validate_brief(_load(study.directory / "brief.json"))
    questions = {q["id"]: q for q in documents["questions"]["candidates"]}
    records = {entry["id"]: entry for entry in state["execution"]["experiments"]}
    single = len(synthesis["answers"]) == 1
    title = questions[synthesis["answers"][0]["rq_id"]]["question"] if single else brief["name"]
    lines = [f"# {_prose(title)}",
             "Working draft for review. The interpretation comes from the study synthesis. "
             "The tables use retained final evaluations.",
             "## Research questions and findings"]
    for answer in synthesis["answers"]:
        question = questions[answer["rq_id"]]
        if not single:
            lines.append(f"### {answer['rq_id']} · {_prose(question['question'])}")
        lines.extend([_prose(question["importance"]),
                      f"**{answer['verdict'].replace('_', ' ').capitalize()}** · {_prose(answer['answer'])}"])

    lines.append("## Prior evidence and hypotheses")
    for work in documents["literature"]["works"]:
        lines.append(f"**{work['source_id']}** · {_prose(work['findings'])} {_prose(work['limitations'])}")
    for gap in documents["gap"]["gaps"]:
        lines.extend([f"**{gap['id']}** · {_prose(gap['statement'])} ({', '.join(gap['source_ids'])})",
                      f"**Counterevidence** · {_prose(gap['counterevidence'])}"])
    for h in documents["proposal"]["hypotheses"]:
        lines.extend([f"**{h['id']}** · {_prose(h['statement'])}", f"**Proposed mechanism** · {_prose(h['mechanism'])}",
                      f"**Falsification** · {_prose(h['falsification'])}"])

    lines.append("## Methods")
    for exp in documents["design"]["experiments"]:
        lines.extend([f"### {exp['id']} · {', '.join(exp['hypothesis_ids'])}", _prose(exp["comparison"]),
                      f"**Metric** · {_prose(exp['metric'])}", _prose(exp["analysis_plan"]),
                      f"**Controls** · {_prose(' '.join(exp['controls']))}",
                      f"**Decision rules** · {_prose(exp['success_rule'])} {_prose(exp['failure_rule'])}",
                      f"**Uncertainty** · {_prose(exp['uncertainty'])}"])

    lines.append("## Final measurements")
    for exp in documents["design"]["experiments"]:
        lines.extend(_results(study, exp, records[exp["id"]]))

    lines.append("## Interpretation and limitations")
    for item in synthesis["contributions"]:
        lines.append(f"**{item['hypothesis_id']} · {item['status'].replace('_', ' ')}** · {_prose(item['statement'])}")
    for answer in synthesis["answers"]:
        lines.append(f"**{answer['rq_id']} limitations** · {_prose(' '.join(answer['limitations']))}")
        lines.append(f"**Alternative explanations** · {_prose(' '.join(answer['alternative_explanations']))}")
        if answer["evidence_ids"]:
            lines.append("**Cited observations** · " + ", ".join(f"`{oid}`" for oid in answer["evidence_ids"]))
    limits = documents["literature"]["coverage_limits"] + documents["design"]["limitations"]
    lines.extend(["### Coverage and design limits", "\n".join("- " + _prose(item) for item in limits)])
    lines.extend(["## Open questions", "\n".join("- " + _prose(q) for q in synthesis["next_questions"]),
                  f"## Sources as of {brief['as_of']}"])
    for source in brief["sources"]:
        url = quote(source["url"], safe=":/?&=+%#@,")
        lines.append(f"**{source['id']}** · [{_prose(source['title'])}]({url}) · "
                     f"[Retained text](sources/{source['id']}.txt)")
    lines.append("[Execution evidence](evidence.json) · [Synthesis](conclusion.json)")
    return "\n\n".join(lines) + "\n"
