"""Explicitly scripted study with synthetic sources and real local measurements.

The fixture is a workflow example. It performs no literature retrieval, model
inference, novelty assessment, or independent scientific review.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .drivers import ScriptedDemoDriver


_FIXTURES = Path(__file__).parent / "fixtures"


class ScriptedStudyDriver:
    """Fixed research narrative; the final answer follows the execution registry."""

    name = "scripted-study-demo (synthetic sources; no model calls)"

    def respond(self, role: str, payload: dict) -> dict:
        if role in {"ideate", "implement", "review"}:
            return ScriptedDemoDriver().respond(role, payload)
        if role == "synthesis":
            return self._synthesize(payload["evidence"])
        fixtures = json.loads((_FIXTURES / "study-responses.json").read_text(encoding="utf-8"))
        if role not in fixtures:
            raise ValueError(f"unknown phase: {role}")
        response = fixtures[role]
        if role == "design":
            for experiment in response["experiments"]:
                experiment["sources"] = {
                    key: (_FIXTURES / (key + ".py")).read_text(encoding="utf-8")
                    for key in ("baseline", "search_evaluator", "final_evaluator")
                }
        return response

    @staticmethod
    def _synthesize(evidence: dict) -> dict:
        experiments = [item for item in evidence["experiments"] if "H1" in item["hypothesis_ids"]]
        observations = [item for experiment in experiments for item in experiment["observations"]]
        evidence_ids = [item["id"] for item in observations]
        expected = {(candidate, seed) for candidate in ("baseline", "selected") for seed in (101, 202)}
        complete = (
            len(experiments) == 1
            and experiments[0]["id"] == "location_comparison"
            and all(item["status"] == "complete" and item["final_correct"] for item in experiments)
            and len(observations) == len(expected)
            and {(item["candidate"], item["seed"]) for item in observations} == expected
            and all(item["correct"] and item["kind"] == "final" for item in observations)
        )
        errors = {"baseline": [], "selected": []}
        for item in observations:
            value = item["metrics"].get("mean_absolute_error")
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                complete = False
            elif item["candidate"] in errors:
                errors[item["candidate"]].append(value)
        verdict = "inconclusive"
        answer = (
            "The execution registry does not contain a valid complete final comparison, "
            "so no performance answer is justified."
        )
        if complete:
            baseline = math.fsum(errors["baseline"]) / len(errors["baseline"])
            selected = math.fsum(errors["selected"]) / len(errors["selected"])
            reduction = baseline - selected
            verdict = "supported" if selected <= 0.5 and reduction >= 0.5 else "not_supported"
            answer = (
                f"On the measured prespecified synthetic final workload, baseline mean absolute error "
                f"was {baseline:.6f}, selected error was {selected:.6f}, and the reduction was "
                f"{reduction:.6f}. The prespecified threshold is {verdict.replace('_', ' ')}. "
                "This is a descriptive result for these measurements only; it does not establish "
                "a causal mechanism or general estimator superiority."
            )
        contribution_status = "unresolved" if verdict == "inconclusive" else verdict
        return {
            "answers": [{
                "rq_id": "RQ1", "verdict": verdict, "answer": answer,
                "hypothesis_ids": ["H1"], "experiment_ids": ["location_comparison"],
                "evidence_ids": evidence_ids,
                "limitations": [
                    "The result applies only to the measured synthetic workload and fixed final seeds; "
                    "there is no population inference or real-world validation.",
                    "A contamination-removal ablation is unperformed, so the proposed mechanism "
                    "remains unverified and its causal interpretation is inconclusive.",
                    "The source corpus is authored synthetic notes, not a real literature search; "
                    "no latest-coverage or novelty claim is justified.",
                ],
                "alternative_explanations": [
                    "The positive-outlier generator and selected contamination magnitudes may favor "
                    "the median without indicating broad robustness.",
                    "Other established robust estimators, clean-sample efficiency, and sampling "
                    "variation have not been adequately compared.",
                ],
            }],
            "contributions": [{
                "hypothesis_id": "H1", "status": contribution_status,
                "statement": (
                    "The registry provides a traceable local performance comparison to the extent "
                    "allowed by its final validity and measured threshold. This is a workflow "
                    "demonstration with no novelty claim; the suggested mechanism is unverified."
                ),
                "evidence_ids": evidence_ids,
            }],
            "next_questions": [
                "Does the effect persist in a separately prespecified contamination-removal and "
                "rate-sweep ablation, including clean-sample efficiency?",
                "How do a trimmed mean and other established robust estimators compare under "
                "symmetric, negative, and majority contamination?",
                "Which external primary sources and benchmarks challenge this narrow result? "
                "Retrieve and review them before designing a new confirmatory study.",
            ],
        }


def run_study_demo(directory: Path) -> tuple[dict, Path]:
    """Run the full trusted local fixture in a new directory, without API calls."""
    from .study import Study
    from .study_report import render_study_report

    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    study = Study.create(_FIXTURES / "study-brief.json", directory)
    driver = ScriptedStudyDriver()
    study.plan(driver)
    study.execute(driver)
    state = study.synthesize(driver)
    return state, render_study_report(study)
