"""A retrospective experiment-selection study on the public rTaste records."""

from __future__ import annotations

import hashlib
from pathlib import Path
from statistics import mean

from .contracts import finite
from .study import Study
from .study_report import render_study_report

_FIXTURES = Path(__file__).parent / "fixtures"
_DATA_SHA256 = "ed25b7153b6d36ae0035e2acfcefebe3e93a1b97cca8a23f66a49e9a2b93ac17"
# Campaign seed IDs are paper identifiers with the decimal point removed.
_DEV = (260802602, 260806867, 260904199, 260911699)
_FINAL = (260918605, 260926796, 260929233)

OBJECTIVES = {
    "good_bno": "a sound, valuable, new experiment that goes beyond the paper and is non-obvious",
    "good": "a sound, valuable and new experiment",
    "event": "occurrence of the registered event",
    "informative": "a sound experiment with informative evidence, including contrary evidence",
    "auditors_first": "credit for the auditors' top pick, split across ties",
}

# Each expression is fixed package code. The CLI never accepts candidate source for this run.
_POLICIES = (
    ("Uniform random", "0"),
    ("Written first", "-slot"),
    ("Proposer's top choice", "-rank"),
    ("Lowest mean rank across six judges", "-rank_sum"),
    ("Highest registered event forecast", "forecast"),
)
_LIMITS = [
    "Seven public NLP papers and model judgments limit external validity. This retrospective split "
    "was chosen after the data were public. No independent replication or prospective inference follows.",
    "One pick per group equalizes the number of experiments. Their compute costs and targets differ.",
]


def _candidate(index):
    return (f"POLICY_ID = {index}\n\n"
            "def priority(slot, rank, forecast, rank_sum):\n"
            f"    return {_POLICIES[index][1]}\n")


def _programs(objective):
    # Embed split-specific data to keep the evaluators standalone under Campaign's contract.
    data = (_FIXTURES / "taste-data.txt").read_text(encoding="utf-8")
    if hashlib.sha256(data.encode()).hexdigest() != _DATA_SHA256:
        raise ValueError("Bundled rTaste projection changed")
    header, *rows = data.splitlines()
    template = (_FIXTURES / "taste_evaluator.py").read_text(encoding="utf-8")
    sources = {"baseline": _candidate(0)}
    for phase, seeds in (("search", _DEV), ("final", _FINAL)):
        split = [r for r in rows if int(r.split(",")[0].replace(".", "")) in seeds]
        text = "\n".join([header, *split]) + "\n"
        sources[f"{phase}_evaluator"] = template + f"\nif __name__ == '__main__':\n    main({text!r}, {objective!r})\n"
    return sources


class TasteDriver:
    """Run trusted selectors on the archived forecasts and score against recorded outcomes."""

    def __init__(self, objective):
        if objective not in OBJECTIVES:
            raise ValueError(f"Unknown rTaste objective: {objective}")
        self.name = f"rTaste-v1/{objective} (scripted replay)"
        self.objective = objective
        self.question = (
            "Does a selector chosen on four rTaste papers beat uniform selection "
            f"on three other papers for {objective}?"
        )

    def respond(self, role, payload):
        if role == "questions":
            return {
                "candidates": [{
                    "id": "RQ1", "question": self.question,
                    "importance": "With one trial per group, which existing signal should guide allocation?",
                    "feasibility": "The archive contains forecasts, rankings and outcomes for all five slots.",
                    "decision": "pursue", "reason": f"The archive measures {OBJECTIVES[self.objective]}.",
                }],
                "selected_rq_ids": ["RQ1"],
            }
        if role == "literature":
            return {
                "works": [{
                    "source_id": "rtaste", "role": "recent",
                    "method": "Read the supplied rTaste dataset note.",
                    "findings": "Rows link registered forecasts and rankings to subsequent execution outcomes.",
                    "limitations": "Several groups share each source paper. Quality judgments come from models.",
                    "quote": "The released data contains 83 groups of five registered experiments on seven seed papers.",
                }],
                "coverage": "sufficient", "coverage_limits": ["A fixed archive for this replay only."],
                "search_queries": ["Local rTaste dataset note. No online search."],
            }
        if role == "gap":
            return {
                "decision": "proceed", "rationale": "A fixed split permits a local test of selector transfer.",
                "gaps": [{
                    "id": "G1", "rq_id": "RQ1", "source_ids": ["rtaste"],
                    "statement": "Which rule transfers across the specified development and final paper sets?",
                    "insufficiency": "The pooled frequencies alone cannot answer this comparison.",
                    "counterevidence": "Different papers or evaluation preferences could reverse the ordering.",
                }],
            }
        if role == "proposal":
            return {"hypotheses": [{
                "id": "H1", "rq_id": "RQ1", "gap_id": "G1",
                "statement": f"The development winner beats uniform selection on final mean {self.objective}.",
                "mechanism": "Pre-execution ranks or forecasts might distinguish valuable follow-ups.",
                "assumptions": ["The fixed objective is a useful proxy on both paper sets."],
                "alternatives": ["Writing order or a paper-specific advantage may explain the scores."],
                "falsification": "With complete valid evidence, a tie or loss rejects the strict gain.",
                "contribution": "A replayable assessment of whether the chosen rule improves on chance.",
            }]}
        if role == "design":
            return self._design()
        if role == "synthesis":
            return self._synthesize(payload["evidence"])
        index = payload["cycle"]
        if role == "ideate":
            name = _POLICIES[index][0]
            return {
                "title": name, "hypothesis": f"{name} improves development mean {self.objective}.",
                "falsification": "No improvement over the incumbent on the four development papers.",
                "plan": ["Choose one slot per group with uniform tie breaking in expectation."],
                "rubric_ids": ["one_pick"],
            }
        if role == "implement":
            return {"source": _candidate(index)}
        if role == "review":
            return {
                "accepted": payload["evaluation"]["correct"] and payload["candidate_source"] == _candidate(index),
                "rationale": "Check the scheduled selector and evaluator validity. Retain unsuccessful results.",
            }
        raise ValueError(f"Unknown role: {role}")

    def _design(self):
        cycles = len(_POLICIES) - 1
        return {"experiments": [{
            "id": "selection", "hypothesis_ids": ["H1"], "purpose": "comparison",
            "comparison": "Compare uniform choice with four rules. Use proposal order, the proposer's rank, "
                          "the mean of six judge ranks or the proposer's event forecast.",
            "metric": f"{self.objective} measures {OBJECTIVES[self.objective]}. Higher rates are better.",
            "analysis_plan": "Average within groups of tied picks, then across groups per paper, then across "
                             "papers equally. Keep the incumbent on development ties. Compare the frozen "
                             "winner with uniform choice once on three other papers.",
            "success_rule": "All final observations are valid and the selected mean strictly exceeds uniform.",
            "failure_rule": "Equal or lower means no gain. Missing or invalid evidence is inconclusive.",
            "controls": ["Use identical groups for both policies. Average ties exactly.",
                         "Use disjoint source papers for search and final assessment."],
            "ablation": "No causal mechanism is tested. The alternative policies are search controls.",
            "uncertainty": "A descriptive split with only three final papers.",
            "confounders": ["Task difficulty, proposal order, calibration and evaluator preferences."],
            "task": {
                "version": 1, "name": "rTaste selector comparison", "question": self.question,
                "baseline": "baseline.py", "search_evaluator": "search_evaluator.py",
                "final_evaluator": "final_evaluator.py", "direction": "maximize",
                "search_seeds": list(_DEV), "final_seeds": list(_FINAL),
                "rubrics": {"one_pick": "Allocate one choice per registered group, splitting ties equally."},
                "budget": {"cycles": cycles, "agent_calls": 3 * cycles,
                           "search_evaluations": len(_DEV) * (cycles + 1),
                           "final_evaluations": len(_FINAL) * 2},
                "timeout_seconds": 10,
            },
            "sources": _programs(self.objective),
        }], "limitations": _LIMITS.copy()}

    def _synthesize(self, evidence):
        experiment, = evidence["experiments"]
        observations = experiment["observations"]
        refs = [o["id"] for o in observations]
        answer = "No valid complete comparison is available. The run cannot establish a gain."
        verdict = "inconclusive"
        expected = {(label, seed) for label in ("baseline", "selected") for seed in _FINAL}
        complete = (
            experiment["status"] == "complete" and experiment["final_correct"]
            and len(observations) == len(expected)
            and {(o["candidate"], o["seed"]) for o in observations} == expected
            and all(o["correct"] and o["kind"] == "final" and self._valid_metrics(o) for o in observations)
        )
        if complete:
            baseline = [o for o in observations if o["candidate"] == "baseline"]
            selected = [o for o in observations if o["candidate"] == "selected"]
            ids = {o["metrics"]["policy_id"] for o in selected}
            if len(ids) == 1 and all(o["metrics"]["policy_id"] == 0 for o in baseline):
                name = _POLICIES[ids.pop()][0]
                base = mean(o["score"] for o in baseline)
                score = mean(o["score"] for o in selected)
                misses = mean(o["metrics"]["informative_miss"] for o in selected)
                verdict = "supported" if score > base else "not_supported"
                result = "improved" if score > base else "did not improve"
                answer = (
                    f"{name} {result} on uniform selection for {self.objective}. Across the three "
                    f"final papers the selected rule scored {score:.2%} versus {base:.2%} "
                    f"({100 * (score - base):+.2f} percentage points). "
                    f"On average, {misses:.2%} of selected trials yielded sound, informative evidence despite missing "
                    "their registered event, with papers weighted equally."
                )
        return {
            "answers": [{
                "rq_id": "RQ1", "verdict": verdict, "answer": answer, "hypothesis_ids": ["H1"],
                "experiment_ids": ["selection"], "evidence_ids": refs, "limitations": _LIMITS.copy(),
                "alternative_explanations": ["A few paper-specific conditions may dominate the comparison."],
            }],
            "contributions": [{
                "hypothesis_id": "H1", "status": "unresolved" if verdict == "inconclusive" else verdict,
                "statement": f"Strict improvement over uniform selection on final {self.objective} in this replay.",
                "evidence_ids": refs,
            }],
            "next_questions": ["Would the same frozen rule transfer to new papers under equal compute budgets?"],
        }

    def _valid_metrics(self, observation):
        metrics = observation["metrics"]
        policy_id = metrics.get("policy_id")
        return (
            type(policy_id) is int and 0 <= policy_id < len(_POLICIES)
            and all(finite(metrics.get(k)) and 0 <= metrics[k] <= 1
                    for k in (self.objective, "informative_miss"))
            and metrics[self.objective] == observation["score"]
        )


def taste_inputs(objective: str = "good_bno") -> tuple[Path, TasteDriver]:
    return _FIXTURES / "taste-brief.json", TasteDriver(objective)


def run_taste_study(directory: Path, *, objective="good_bno") -> tuple[dict, Path]:
    """Replay archived decisions with a bounded campaign and a sealed paper-level comparison."""
    brief, driver = taste_inputs(objective)
    directory.mkdir(parents=True, exist_ok=False)
    study = Study.create(brief, directory)
    if study.plan(driver)["status"] == "planned":
        if study.execute(driver)["status"] == "awaiting_synthesis":
            study.synthesize(driver)
    return study.status(), render_study_report(study)
