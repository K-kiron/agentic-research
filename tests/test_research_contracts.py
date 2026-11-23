from copy import deepcopy

import pytest

from agentic_research.research_contracts import STAGES, STAGE_INSTRUCTIONS, validate_brief, validate_stage


def corpus():
    return {"source1": {"id": "source1", "title": "Synthetic source", "url": "https://example.org/note",
                        "published": None, "accessed": "2026-01-01", "text": "Exact source statement."}}


def literature():
    return {"works": [{"source_id": "source1", "role": "foundational", "method": "Fixture",
                       "findings": "Observed", "limitations": "Synthetic", "quote": "Exact source statement."}],
            "coverage": "sufficient", "coverage_limits": ["Only supplied corpus"], "search_queries": ["query"]}


def test_literature_accepts_grounded_quote_and_rejects_invented_quote():
    result = literature()
    assert validate_stage("literature", result, {}, corpus()) is result
    result["works"][0]["quote"] = "Invented statement"
    with pytest.raises(ValueError, match="quote"):
        validate_stage("literature", result, {}, corpus())


def brief():
    return {"version": 1, "name": "Synthetic study", "topic": "Compare estimators", "as_of": "2026-01-02",
            "sources": [{"id": "source1", "title": "Synthetic source", "url": "https://example.org/note",
                         "published": None, "accessed": "2026-01-01", "path": "source.txt"}],
            "budget": {"agent_calls": 6}}


def planning():
    rq = "Does the candidate improve the score?"
    task = {"version": 1, "name": "comparison", "question": rq, "baseline": "baseline.py",
            "search_evaluator": "search_evaluator.py", "final_evaluator": "final_evaluator.py",
            "search_seeds": [1], "final_seeds": [2, 3], "rubrics": {"correct": "Valid result"},
            "direction": "maximize", "budget": {"cycles": 1, "agent_calls": 3,
            "search_evaluations": 2, "final_evaluations": 4}, "timeout_seconds": 5}
    return {
        "questions": {"candidates": [{"id": "rq1", "question": rq, "importance": "Useful comparison",
                       "feasibility": "Small workload", "decision": "pursue", "reason": "Testable"}],
                      "selected_rq_ids": ["rq1"]},
        "literature": literature(),
        "gap": {"decision": "proceed", "rationale": "Missing comparison", "gaps": [{"id": "g1", "rq_id": "rq1",
                "statement": "Not tested here", "source_ids": ["source1"], "insufficiency": "Limited sample",
                "counterevidence": "May fail under other conditions"}]},
        "proposal": {"hypotheses": [{"id": "h1", "rq_id": "rq1", "gap_id": "g1", "statement": "Score improves",
                     "mechanism": "Different estimator", "assumptions": ["Stable data"], "alternatives": ["Noise"],
                     "falsification": "No improvement", "contribution": "Expected comparison result"}]},
        "design": {"experiments": [{"id": "e1", "hypothesis_ids": ["h1"], "purpose": "comparison",
                   "comparison": "Baseline versus candidate", "metric": "Score", "analysis_plan": "Compare all seeds",
                   "success_rule": "Higher score", "failure_rule": "No improvement", "controls": ["Same seeds"],
                   "ablation": "Not applicable to one operation", "uncertainty": "Small sample",
                   "confounders": ["Synthetic workload"], "task": task,
                   "sources": {"baseline": "def value():\n    return 1\n", "search_evaluator": "pass\n",
                               "final_evaluator": "pass\n"}}], "limitations": ["Offline fixture"]}}


def test_valid_brief_and_planning_chain():
    assert validate_brief(brief()) == brief()
    documents = {}
    fixture = planning()
    assert tuple(fixture) == STAGES[:-1]
    assert all(STAGE_INSTRUCTIONS[role].strip() for role in STAGES)
    for role, result in fixture.items():
        assert validate_stage(role, result, documents, corpus()) is result
        documents[role] = result


@pytest.mark.parametrize("mutate", [
    lambda b: b.update(version=True), lambda b: b["budget"].update(agent_calls=True),
    lambda b: b.update(as_of="2026-1-02"), lambda b: b["sources"][0].update(accessed="2026-01-03"),
    lambda b: b["sources"][0].update(published="2026-01-02"),
    lambda b: b["sources"][0].update(url="https://user:secret@example.org"),
    lambda b: b["sources"].append(deepcopy(b["sources"][0])),
    lambda b: b["sources"][0].update(id="../escape"), lambda b: b.update(extra="unexpected"),
])
def test_invalid_brief(mutate):
    value = brief()
    mutate(value)
    with pytest.raises(ValueError):
        validate_brief(value)


def test_gap_cannot_proceed_without_all_selected_questions():
    documents = planning()
    documents["questions"]["candidates"].append(dict(documents["questions"]["candidates"][0], id="rq2"))
    documents["questions"]["selected_rq_ids"].append("rq2")
    with pytest.raises(ValueError, match="selected"):
        validate_stage("gap", documents["gap"], documents, corpus())


def execution():
    observations = []
    for candidate in ("baseline", "selected"):
        for seed in (2, 3):
            observations.append({"id": f"e1:{candidate}:{seed}",
                                 "path": f"experiments/e1/run/final/{candidate}-{seed}.json",
                                 "sha256": "a" * 64, "kind": "final", "candidate": candidate,
                                 "seed": seed, "correct": True, "score": 1, "metrics": {"value": 1}})
    return {"experiments": [{"id": "e1", "hypothesis_ids": ["h1"], "status": "complete", "final_correct": True,
                            "observations": observations,
                            "state": {"path": "experiments/e1/run/state.json", "sha256": "b" * 64}}]}


def synthesis():
    ids = [o["id"] for o in execution()["experiments"][0]["observations"]]
    return {"answers": [{"rq_id": "rq1", "verdict": "supported", "answer": "Supported on this workload",
                         "hypothesis_ids": ["h1"], "experiment_ids": ["e1"], "evidence_ids": ids,
                         "limitations": ["Small sample"], "alternative_explanations": ["Noise"]}],
            "contributions": [{"hypothesis_id": "h1", "status": "supported", "statement": "Bounded result",
                               "evidence_ids": ids}], "next_questions": ["Does this generalize?"]}


def test_synthesis_requires_all_final_observations_including_both_candidates():
    result = synthesis()
    assert validate_stage("synthesis", result, planning(), corpus(), execution()) is result
    result["answers"][0]["evidence_ids"] = result["answers"][0]["evidence_ids"][1:]
    with pytest.raises(ValueError, match="observations"):
        validate_stage("synthesis", result, planning(), corpus(), execution())


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(answers=[]), lambda r: r.update(contributions=[]),
    lambda r: r["answers"].append(deepcopy(r["answers"][0])),
    lambda r: r["contributions"].append(deepcopy(r["contributions"][0])),
    lambda r: r["answers"][0].update(hypothesis_ids=[]),
    lambda r: r["answers"][0].update(experiment_ids=[]),
    lambda r: r["answers"][0].update(evidence_ids=[]),
    lambda r: r["answers"][0].update(limitations=[]),
    lambda r: r["answers"][0].update(alternative_explanations=[]),
    lambda r: r["contributions"][0].update(evidence_ids=[]), lambda r: r.update(next_questions=[]),
    lambda r: r["answers"][0].update(verdict="inconclusive"),
])
def test_synthesis_rejects_omission_and_unsupported_contribution(mutate):
    result = synthesis()
    mutate(result)
    with pytest.raises(ValueError):
        validate_stage("synthesis", result, planning(), corpus(), execution())


@pytest.mark.parametrize("mutate", [
    lambda e: e.update(experiments=[]),
    lambda e: e["experiments"].append(deepcopy(e["experiments"][0])),
    lambda e: e["experiments"][0].update(hypothesis_ids=[]),
    lambda e: e["experiments"][0].update(status="blocked"),
    lambda e: e["experiments"][0].update(final_correct=False),
    lambda e: e["experiments"][0]["observations"].pop(),
    lambda e: e["experiments"][0]["observations"][0].update(seed=True),
    lambda e: e["experiments"][0]["observations"][0].update(score=True),
    lambda e: e["experiments"][0]["observations"][0].update(score=float("inf")),
    lambda e: e["experiments"][0]["observations"][0].update(path="../outside.json"),
    lambda e: e["experiments"][0]["observations"][0].update(sha256="invalid"),
    lambda e: e["experiments"][0]["observations"][0].update(id="e1:selected:2"),
])
def test_synthesis_rejects_invalid_or_incomplete_execution_evidence(mutate):
    evidence = execution()
    mutate(evidence)
    with pytest.raises(ValueError):
        validate_stage("synthesis", synthesis(), planning(), corpus(), evidence)


def test_failed_experiment_can_only_support_inconclusive_answer_and_unresolved_contribution():
    evidence = execution()
    evidence["experiments"][0].update(status="blocked", final_correct=False, observations=[])
    result = synthesis()
    result["answers"][0].update(verdict="inconclusive", evidence_ids=[])
    result["contributions"][0].update(status="unresolved", evidence_ids=[])
    assert validate_stage("synthesis", result, planning(), corpus(), evidence) is result


@pytest.mark.parametrize("role,mutate", [
    ("questions", lambda r: r.update(selected_rq_ids=[])),
    ("questions", lambda r: r["candidates"][0].update(id="../invalid")),
    ("questions", lambda r: r["candidates"][0].update(importance="")),
    ("literature", lambda r: r["works"][0].update(source_id="unregistered")),
    ("literature", lambda r: r["works"].append(deepcopy(r["works"][0]))),
    ("literature", lambda r: r.update(works=[])),
    ("gap", lambda r: r["gaps"][0].update(source_ids=["unread"])),
    ("gap", lambda r: r["gaps"][0].update(rq_id="unselected")),
    ("proposal", lambda r: r["hypotheses"][0].update(gap_id="missing")),
    ("proposal", lambda r: r["hypotheses"][0].update(alternatives=[])),
    ("design", lambda r: r["experiments"][0].update(hypothesis_ids=["unknown"])),
    ("design", lambda r: r["experiments"][0].update(purpose="robustness")),
    ("design", lambda r: r["experiments"][0]["task"].update(question="Wrong RQ")),
    ("design", lambda r: r["experiments"][0]["task"].update(final_evaluator="../final.py")),
    ("design", lambda r: r["experiments"][0]["task"].update(final_seeds=[True])),
    ("design", lambda r: r["experiments"][0]["sources"].update(baseline="this is not Python!")),
])
def test_planning_rejects_invalid_references_and_unsafe_design(role, mutate):
    documents = planning()
    result = deepcopy(documents[role])
    mutate(result)
    with pytest.raises(ValueError):
        validate_stage(role, result, documents, corpus())


@pytest.mark.parametrize("role", STAGES)
@pytest.mark.parametrize("extra", [True, False])
def test_stage_objects_are_closed(role, extra):
    documents = planning()
    result = synthesis() if role == "synthesis" else deepcopy(documents[role])
    if extra:
        result["extra"] = "unexpected"
    else:
        result.pop(next(iter(result)))
    with pytest.raises(ValueError):
        validate_stage(role, result, documents, corpus(), execution())


def test_empty_source_corpus_and_rejected_or_revision_decisions():
    value = brief()
    value["sources"] = []
    assert validate_brief(value) is value
    result = literature()
    result.update(works=[], coverage="insufficient")
    assert validate_stage("literature", result, {}, {}) is result
    documents = planning()
    documents["questions"]["candidates"][0]["decision"] = "reject"
    documents["questions"]["selected_rq_ids"] = []
    assert validate_stage("questions", documents["questions"], {}, {}) is documents["questions"]
    for decision in ("stop", "revise"):
        documents = planning()
        documents["gap"].update(decision=decision, gaps=[])
        assert validate_stage("gap", documents["gap"], documents, corpus()) is documents["gap"]
        with pytest.raises(ValueError):
            validate_stage("proposal", documents["proposal"], documents, corpus())


def test_synthesis_cannot_omit_failed_planned_test():
    documents = planning()
    documents["design"]["experiments"].append(dict(deepcopy(documents["design"]["experiments"][0]), id="e2"))
    evidence = execution()
    evidence["experiments"].append({"id": "e2", "hypothesis_ids": ["h1"], "status": "final_failed",
                                    "final_correct": False, "observations": [],
                                    "state": {"path": "experiments/e2/run/state.json", "sha256": "b" * 64}})
    result = synthesis()
    result["answers"][0].update(verdict="inconclusive")
    result["contributions"][0].update(status="unresolved")
    with pytest.raises(ValueError, match="all and only experiments"):
        validate_stage("synthesis", result, documents, corpus(), evidence)
    result["answers"][0]["experiment_ids"].append("e2")
    assert validate_stage("synthesis", result, documents, corpus(), evidence) is result


def test_synthesis_cannot_cross_question_hypothesis_or_evidence_links():
    documents = planning()
    documents["questions"]["candidates"].append(dict(documents["questions"]["candidates"][0], id="rq2"))
    documents["questions"]["selected_rq_ids"].append("rq2")
    documents["gap"]["gaps"].append(dict(documents["gap"]["gaps"][0], id="g2", rq_id="rq2"))
    documents["proposal"]["hypotheses"].append(dict(documents["proposal"]["hypotheses"][0],
                                                 id="h2", rq_id="rq2", gap_id="g2"))
    documents["design"]["experiments"].append(dict(deepcopy(documents["design"]["experiments"][0]),
                                                 id="e2", hypothesis_ids=["h2"]))
    evidence = execution()
    second = deepcopy(evidence["experiments"][0])
    second.update(id="e2", hypothesis_ids=["h2"])
    second["state"]["path"] = "experiments/e2/run/state.json"
    for obs in second["observations"]:
        obs["id"] = obs["id"].replace("e1:", "e2:")
        obs["path"] = obs["path"].replace("/e1/", "/e2/")
    evidence["experiments"].append(second)
    result = synthesis()
    second_ids = [o["id"] for o in second["observations"]]
    result["answers"].append(dict(deepcopy(result["answers"][0]), rq_id="rq2", hypothesis_ids=["h2"],
                                  experiment_ids=["e2"], evidence_ids=second_ids))
    result["contributions"].append(dict(result["contributions"][0], hypothesis_id="h2", evidence_ids=second_ids))
    assert validate_stage("synthesis", result, documents, corpus(), evidence) is result
    result["answers"][0]["evidence_ids"] = second_ids
    with pytest.raises(ValueError):
        validate_stage("synthesis", result, documents, corpus(), evidence)


@pytest.mark.parametrize("reserved", ["CON", "prn", "AuX", "NUL", "COM1", "com9", "LPT1", "lpt9"])
def test_windows_device_ids_are_rejected_for_source_and_experiment_paths(reserved):
    value = brief()
    value["sources"][0]["id"] = reserved
    with pytest.raises(ValueError, match="id"):
        validate_brief(value)
    documents = planning()
    documents["design"]["experiments"][0]["id"] = reserved
    with pytest.raises(ValueError, match="id"):
        validate_stage("design", documents["design"], documents, corpus())


def test_source_and_experiment_ids_cannot_collide_on_case_insensitive_filesystems():
    value = brief()
    value["sources"].append(dict(value["sources"][0], id="Source1"))
    with pytest.raises(ValueError, match="unique"):
        validate_brief(value)
    documents = planning()
    documents["design"]["experiments"].append(dict(deepcopy(documents["design"]["experiments"][0]), id="E1"))
    with pytest.raises(ValueError, match="unique"):
        validate_stage("design", documents["design"], documents, corpus())


def test_references_remain_case_sensitive():
    documents = planning()
    documents["design"]["experiments"][0]["hypothesis_ids"] = ["H1"]
    with pytest.raises(ValueError, match="references"):
        validate_stage("design", documents["design"], documents, corpus())
