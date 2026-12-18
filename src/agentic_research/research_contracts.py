"""Closed research-stage contracts and source/evidence traceability checks.

These checks establish structure and links, not scientific truth or novelty.
"""

from datetime import date
import re
from urllib.parse import urlsplit

from .contracts import finite, shape, text, validate_spec


STAGES = ("questions", "literature", "gap", "proposal", "design", "synthesis")
STAGE_INSTRUCTIONS = {
    "questions": "Return candidates [{id,question,importance,feasibility,decision,reason}] and selected_rq_ids. "
                 "Evaluate importance and feasibility; decision is pursue or reject. Select exactly all pursue IDs. "
                 "An empty selection rejects the study. Do not claim established research quality.",
    "literature": "Return works [{source_id,role,method,findings,limitations,quote}], coverage, coverage_limits, "
                  "search_queries. Role is foundational, recent or other. Coverage asks ONLY if prior work "
                  "is adequate to formulate a bounded hypothesis and design a test within the proposed scope. "
                  "Choose sufficient when it supports the motivating premise, a meaningful comparator and "
                  "an operational measure. Choose insufficient if one of those is missing or unsupported. "
                  "A missing direct answer is a potential research gap for the next stage, never by itself a "
                  "reason for insufficient coverage. Describe it in coverage_limits. "
                  "Use only supplied sources; quote exact nonempty source substrings. Explain corpus and search "
                  "limitations. Metadata is supplied provenance, not verified bibliography or exhaustive retrieval.",
    "gap": "Return decision (proceed, revise, stop), rationale and gaps "
           "[{id,rq_id,statement,source_ids,insufficiency,counterevidence}]. Reference selected questions and "
           "accepted literature works. Proceed must cover every selected question. Discuss contrary evidence. "
           "This is a decision to DESIGN an experiment. It is not an endorsement of the hypothesis or a "
           "deployment recommendation. Proceed if a meaningful open question can be tested with the given "
           "resources. Revise if the question or inputs need changes before testing. Stop if the question is "
           "already resolved or no useful test is possible. Explain any necessary change concretely.",
    "proposal": "Return hypotheses [{id,rq_id,gap_id,statement,mechanism,assumptions,alternatives,falsification,"
                "contribution}]. Cover every selected question; match each gap's question. State expected "
                "contributions and falsifiable mechanisms; these are proposals, not established results.",
    "design": "Return experiments [{id,hypothesis_ids,purpose,comparison,metric,analysis_plan,success_rule,"
              "failure_rule,controls,ablation,uncertainty,confounders,task,sources}] and limitations. Purpose is "
              "comparison, ablation or robustness. Cover all hypotheses and include a comparison. Explicitly "
              "describe controls, ablation applicability and uncertainty. Supply a v1 Campaign task plus "
              "baseline/search_evaluator/final_evaluator Python sources, using those filenames with .py. "
              "Set task.question to a referenced selected RQ's exact question. Planning does not execute code; "
              "structural checks do not establish experimental adequacy.",
    "synthesis": "Return answers [{rq_id,verdict,answer,hypothesis_ids,experiment_ids,evidence_ids,limitations,"
                 "alternative_explanations}], contributions [{hypothesis_id,status,statement,evidence_ids}], "
                 "and next_questions. Answer every selected RQ exactly once, including all its hypotheses and "
                 "all planned tests (including failed/conflicting tests). Verdict is supported, not_supported "
                 "or inconclusive; contribution status is supported, not_supported or unresolved. Cite only "
                 "registered relevant final observations. Decisive verdicts require completed valid tests and "
                 "all baseline and selected final observations. Assess every hypothesis; supported contributions "
                 "require a supported RQ answer. Always explain limitations, alternatives and next questions. "
                 "Evidence traceability is checked; scientific correctness and novelty require human judgment.",
}


def _id(value, label="id"):
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value) is None:
        raise ValueError(f"Invalid {label}")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", value, re.IGNORECASE):
        raise ValueError(f"Invalid {label}: reserved Windows device name")
    return value


def _date(value, label):
    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        raise ValueError(f"Invalid {label}: ISO date required")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {label}: ISO date required") from exc


def validate_brief(brief):
    """Check declared input provenance; reading/snapshotting files belongs to Study."""
    shape(brief, ("version", "name", "topic", "as_of", "sources", "budget"), "brief")
    if type(brief["version"]) is not int or brief["version"] != 1:
        raise ValueError("Only brief version 1 is supported")
    text(brief["name"], "name")
    text(brief["topic"], "topic")
    as_of = _date(brief["as_of"], "as_of")
    shape(brief["budget"], ("agent_calls",), "study budget")
    calls = brief["budget"]["agent_calls"]
    if type(calls) is not int or calls < 0:
        raise ValueError("agent_calls must be a nonnegative integer")
    seen = set()
    for source in _items(brief["sources"], "sources", False):
        shape(source, ("id", "title", "url", "published", "accessed", "path"), "source")
        sid = _id(source["id"], "source id")
        if sid.casefold() in seen:
            raise ValueError("Source IDs must be unique")
        seen.add(sid.casefold())
        for key in ("title", "url", "path"):
            text(source[key], key)
        try:
            parsed = urlsplit(source["url"])
            if (parsed.scheme not in ("http", "https") or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None
                    or any(character.isspace() for character in source["url"])):
                raise ValueError("Invalid source URL")
            parsed.port
        except ValueError as exc:
            raise ValueError("Source URL must use http/https with a hostname and no credentials") from exc
        accessed = _date(source["accessed"], "accessed")
        published = None if source["published"] is None else _date(source["published"], "published")
        if accessed > as_of or (published is not None and (published > as_of or published > accessed)):
            raise ValueError("Source dates must not exceed as_of; published must not exceed accessed")
    return brief


def _items(value, label, nonempty=True):
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f"{label} must be a {'nonempty ' if nonempty else ''}list")
    return value


def _texts(value, label):
    for item in _items(value, label):
        text(item, label)


def _enum(value, choices, label):
    if value not in choices:
        raise ValueError(f"Invalid {label}")


def _refs(values, available, label, nonempty=True):
    result = _items(values, label, nonempty)
    if any(not isinstance(v, str) for v in result):
        raise ValueError(f"{label} must contain reference strings")
    if len(set(result)) != len(result) or not set(result) <= set(available):
        raise ValueError(f"{label} must contain unique registered references")
    return set(result)


def _records(values, label, nonempty=True):
    result = {}
    seen = set()
    for value in _items(values, label, nonempty):
        if not isinstance(value, dict) or "id" not in value:
            raise ValueError(f"{label} requires records with IDs")
        ident = _id(value["id"], label + " id")
        if ident.casefold() in seen:
            raise ValueError(f"{label} IDs must be unique")
        seen.add(ident.casefold())
        result[ident] = value
    return result


def _selected(documents):
    questions = documents.get("questions")
    if not isinstance(questions, dict):
        raise ValueError("Accepted questions required")
    selected = questions["selected_rq_ids"]
    return {q["id"]: q for q in questions["candidates"] if q["id"] in selected}


def _questions(result, documents, sources):
    shape(result, ("candidates", "selected_rq_ids"), "questions")
    candidates = _records(result["candidates"], "candidates")
    pursued = set()
    for qid, candidate in candidates.items():
        shape(candidate, ("id", "question", "importance", "feasibility", "decision", "reason"), "candidate")
        for key in ("question", "importance", "feasibility", "reason"):
            text(candidate[key], key)
        _enum(candidate["decision"], ("pursue", "reject"), "candidate decision")
        if candidate["decision"] == "pursue":
            pursued.add(qid)
    if _refs(result["selected_rq_ids"], candidates, "selected_rq_ids", False) != pursued:
        raise ValueError("selected_rq_ids must equal all pursued candidates")


def _literature(result, documents, sources):
    shape(result, ("works", "coverage", "coverage_limits", "search_queries"), "literature")
    _enum(result["coverage"], ("sufficient", "insufficient"), "coverage")
    _texts(result["coverage_limits"], "coverage_limits")
    _texts(result["search_queries"], "search_queries")
    used = set()
    for work in _items(result["works"], "works", result["coverage"] == "sufficient"):
        shape(work, ("source_id", "role", "method", "findings", "limitations", "quote"), "work")
        sid = work["source_id"]
        if not isinstance(sid, str) or sid not in sources or sid in used:
            raise ValueError("work must reference a unique registered source_id")
        used.add(sid)
        _enum(work["role"], ("foundational", "recent", "other"), "work role")
        for key in ("method", "findings", "limitations", "quote"):
            text(work[key], key)
        if work["quote"] not in sources[sid]["text"]:
            raise ValueError("work quote must be an exact substring of source text")


def _gap(result, documents, sources):
    shape(result, ("decision", "rationale", "gaps"), "gap")
    _enum(result["decision"], ("proceed", "revise", "stop"), "gap decision")
    text(result["rationale"], "rationale")
    selected = _selected(documents)
    if "literature" not in documents or documents["literature"]["coverage"] != "sufficient":
        raise ValueError("Sufficient accepted literature required")
    works = {w["source_id"] for w in documents["literature"]["works"]}
    covered = set()
    gaps = _records(result["gaps"], "gaps", result["decision"] == "proceed")
    for gap in gaps.values():
        shape(gap, ("id", "rq_id", "statement", "source_ids", "insufficiency", "counterevidence"), "gap item")
        _refs([gap["rq_id"]], selected, "gap rq_id")
        _refs(gap["source_ids"], works, "gap source_ids")
        covered.add(gap["rq_id"])
        for key in ("statement", "insufficiency", "counterevidence"):
            text(gap[key], key)
    if result["decision"] == "proceed" and (not selected or covered != set(selected)):
        raise ValueError("Proceed must cover all selected RQs")


def _proposal(result, documents, sources):
    shape(result, ("hypotheses",), "proposal")
    if "gap" not in documents or documents["gap"]["decision"] != "proceed":
        raise ValueError("Proceed gap decision required")
    selected = _selected(documents)
    gaps = {g["id"]: g for g in documents["gap"]["gaps"]}
    covered = set()
    for hypothesis in _records(result["hypotheses"], "hypotheses").values():
        shape(hypothesis, ("id", "rq_id", "gap_id", "statement", "mechanism", "assumptions", "alternatives",
                           "falsification", "contribution"), "hypothesis")
        _refs([hypothesis["rq_id"]], selected, "hypothesis rq_id")
        _refs([hypothesis["gap_id"]], gaps, "hypothesis gap_id")
        if hypothesis["rq_id"] != gaps[hypothesis["gap_id"]]["rq_id"]:
            raise ValueError("Hypothesis RQ must match its referenced gap")
        covered.add(hypothesis["rq_id"])
        for key in ("statement", "mechanism", "falsification", "contribution"):
            text(hypothesis[key], key)
        _texts(hypothesis["assumptions"], "assumptions")
        _texts(hypothesis["alternatives"], "alternatives")
    if covered != set(selected):
        raise ValueError("Hypotheses must cover all selected RQs")


def _design(result, documents, sources):
    shape(result, ("experiments", "limitations"), "design")
    _texts(result["limitations"], "design limitations")
    if "proposal" not in documents:
        raise ValueError("Accepted proposal required")
    hypotheses = {h["id"]: h for h in documents["proposal"]["hypotheses"]}
    selected = _selected(documents)
    covered, purposes = set(), set()
    for exp in _records(result["experiments"], "experiments").values():
        shape(exp, ("id", "hypothesis_ids", "purpose", "comparison", "metric", "analysis_plan", "success_rule",
                    "failure_rule", "controls", "ablation", "uncertainty", "confounders", "task", "sources"),
              "experiment")
        refs = _refs(exp["hypothesis_ids"], hypotheses, "experiment hypothesis_ids")
        covered.update(refs)
        _enum(exp["purpose"], ("comparison", "ablation", "robustness"), "experiment purpose")
        purposes.add(exp["purpose"])
        for key in ("comparison", "metric", "analysis_plan", "success_rule", "failure_rule", "ablation", "uncertainty"):
            text(exp[key], key)
        _texts(exp["controls"], "controls")
        _texts(exp["confounders"], "confounders")
        validate_spec(exp["task"])
        valid_questions = {selected[hypotheses[hid]["rq_id"]]["question"] for hid in refs}
        if exp["task"]["question"] not in valid_questions:
            raise ValueError("Experiment task.question must equal a referenced selected RQ")
        shape(exp["sources"], ("baseline", "search_evaluator", "final_evaluator"), "experiment sources")
        for key, source in exp["sources"].items():
            if exp["task"][key] != key + ".py":
                raise ValueError("Experiment task source paths must use fixed Python filenames")
            text(source, key + " source")
            try:
                compile(source, key + ".py", "exec")
            except (SyntaxError, ValueError, OverflowError) as exc:
                raise ValueError(f"Invalid {key} Python source: {exc}") from exc
    if covered != set(hypotheses):
        raise ValueError("Experiments must cover all hypotheses")
    if "comparison" not in purposes:
        raise ValueError("At least one comparison experiment required")


def _artifact(value, experiment_id, label):
    shape(value, ("path", "sha256"), label)
    path = text(value["path"], label + " path")
    prefix = f"experiments/{experiment_id}/run/"
    if (not path.startswith(prefix) or "\\" in path or ":" in path
            or any(part in ("", ".", "..") for part in path.split("/"))):
        raise ValueError(f"{label} path must stay under {prefix}")
    if not isinstance(value["sha256"], str) or re.fullmatch(r"[a-f0-9]{64}", value["sha256"]) is None:
        raise ValueError(f"{label} requires SHA-256")


def _execution(evidence, experiments):
    shape(evidence, ("experiments",), "execution evidence")
    registry = _records(evidence["experiments"], "execution experiments")
    if set(registry) != set(experiments):
        raise ValueError("Execution evidence must include every planned experiment exactly once")
    observations = {}
    for eid, entry in registry.items():
        shape(entry, ("id", "hypothesis_ids", "status", "final_correct", "observations", "state"), "execution entry")
        if _refs(entry["hypothesis_ids"], experiments[eid]["hypothesis_ids"], "execution hypothesis_ids") != set(
                experiments[eid]["hypothesis_ids"]):
            raise ValueError("Execution hypotheses must equal planned experiment hypotheses")
        _enum(entry["status"], ("ready", "searching", "search_complete", "paused", "limited", "stopped",
                                "blocked", "interrupted", "finalizing", "final_failed", "complete"),
              "execution status")
        if type(entry["final_correct"]) is not bool:
            raise ValueError("final_correct must be Boolean")
        _artifact(entry["state"], eid, "execution state")
        expected = {f"{eid}:{candidate}:{seed}" for candidate in ("baseline", "selected")
                    for seed in experiments[eid]["task"]["final_seeds"]}
        actual = set()
        for observation in _items(entry["observations"], "observations", False):
            shape(observation, ("id", "path", "sha256", "kind", "candidate", "seed", "correct", "score", "metrics"),
                  "observation")
            _enum(observation["kind"], ("final",), "observation kind")
            _enum(observation["candidate"], ("baseline", "selected"), "observation candidate")
            if type(observation["seed"]) is not int:
                raise ValueError("Observation seed must be an integer")
            oid = f"{eid}:{observation['candidate']}:{observation['seed']}"
            if observation["id"] != oid or oid not in expected or oid in actual:
                raise ValueError("Observation IDs must identify unique planned final candidate/seed results")
            actual.add(oid)
            _artifact({key: observation[key] for key in ("path", "sha256")}, eid, "observation")
            if type(observation["correct"]) is not bool or not finite(observation["score"]):
                raise ValueError("Observation requires Boolean correct and finite numeric score")
            if not isinstance(observation["metrics"], dict) or any(
                    not isinstance(k, str) or not k or not finite(v) for k, v in observation["metrics"].items()):
                raise ValueError("Observation metrics must map names to finite numbers")
            observations[oid] = (eid, observation)
        if entry["status"] == "complete" and actual != expected:
            raise ValueError("Complete experiments require all planned final observations")
        if entry["final_correct"] and (entry["status"] != "complete" or actual != expected
                                       or not all(observations[oid][1]["correct"] for oid in actual)):
            raise ValueError("final_correct requires complete and correct final observations")
    return registry, observations


def _decisive(experiment_ids, registry, cited, observations):
    if any(registry[eid]["status"] != "complete" or not registry[eid]["final_correct"] for eid in experiment_ids):
        raise ValueError("Decisive conclusions require complete experiments with final_correct true")
    expected = {oid for oid, (eid, _) in observations.items() if eid in experiment_ids}
    if not expected or cited != expected:
        raise ValueError("Decisive conclusions must cite all relevant final observations")


def _synthesis(result, documents, sources, evidence):
    shape(result, ("answers", "contributions", "next_questions"), "synthesis")
    _texts(result["next_questions"], "next_questions")
    if "proposal" not in documents or "design" not in documents:
        raise ValueError("Accepted proposal and design required for synthesis")
    selected = _selected(documents)
    hypotheses = {h["id"]: h for h in documents["proposal"]["hypotheses"]}
    experiments = {e["id"]: e for e in documents["design"]["experiments"]}
    registry, observations = _execution(evidence, experiments)
    answers = {}
    for answer in _items(result["answers"], "answers"):
        shape(answer, ("rq_id", "verdict", "answer", "hypothesis_ids", "experiment_ids", "evidence_ids",
                       "limitations", "alternative_explanations"), "answer")
        _refs([answer["rq_id"]], selected, "answer rq_id")
        rq_id = answer["rq_id"]
        if rq_id in answers:
            raise ValueError("Exactly one answer required per selected RQ")
        answers[rq_id] = answer
        _enum(answer["verdict"], ("supported", "not_supported", "inconclusive"), "answer verdict")
        text(answer["answer"], "answer")
        _texts(answer["limitations"], "answer limitations")
        _texts(answer["alternative_explanations"], "alternative_explanations")
        hids = {hid for hid, h in hypotheses.items() if h["rq_id"] == rq_id}
        if _refs(answer["hypothesis_ids"], hypotheses, "answer hypothesis_ids") != hids:
            raise ValueError("Answers must reference all and only hypotheses for their RQ")
        eids = {eid for eid, e in experiments.items() if hids & set(e["hypothesis_ids"])}
        if _refs(answer["experiment_ids"], experiments, "answer experiment_ids") != eids:
            raise ValueError("Answers must reference all and only experiments testing their RQ hypotheses")
        relevant = {oid for oid, (eid, _) in observations.items() if eid in eids}
        cited = _refs(answer["evidence_ids"], relevant, "answer evidence_ids", False)
        if answer["verdict"] != "inconclusive":
            _decisive(eids, registry, cited, observations)
    if set(answers) != set(selected):
        raise ValueError("Exactly one answer required per selected RQ")
    assessed = set()
    for contribution in _items(result["contributions"], "contributions"):
        shape(contribution, ("hypothesis_id", "status", "statement", "evidence_ids"), "contribution")
        _refs([contribution["hypothesis_id"]], hypotheses, "contribution hypothesis_id")
        hid = contribution["hypothesis_id"]
        if hid in assessed:
            raise ValueError("Exactly one contribution required per hypothesis")
        assessed.add(hid)
        _enum(contribution["status"], ("supported", "not_supported", "unresolved"), "contribution status")
        text(contribution["statement"], "contribution statement")
        eids = {eid for eid, e in experiments.items() if hid in e["hypothesis_ids"]}
        relevant = {oid for oid, (eid, _) in observations.items() if eid in eids}
        cited = _refs(contribution["evidence_ids"], relevant, "contribution evidence_ids", False)
        if contribution["status"] == "supported" and answers[hypotheses[hid]["rq_id"]]["verdict"] != "supported":
            raise ValueError("Supported contribution requires a supported corresponding RQ answer")
        if contribution["status"] != "unresolved":
            _decisive(eids, registry, cited, observations)
    if assessed != set(hypotheses):
        raise ValueError("Exactly one contribution required per hypothesis")


def validate_stage(role, result, documents, sources, evidence=None):
    """Validate one stage response without changing it."""
    validators = {"questions": _questions, "literature": _literature, "gap": _gap,
                  "proposal": _proposal, "design": _design}
    if not isinstance(role, str) or role not in STAGES:
        raise ValueError(f"Unknown research role: {role}")
    if role == "synthesis":
        _synthesis(result, documents, sources, evidence)
    else:
        validators[role](result, documents, sources)
    return result
