"""Closed, versioned contracts for local experimental campaigns."""

import math
import json


def strict_loads(text):
    """Reject duplicate object keys and nonfinite JSON constants at any depth."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def constant(value):
        raise ValueError(f"Nonfinite JSON constant: {value}")

    def number(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError(f"Nonfinite JSON number: {value}")
        return parsed

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)


def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > 1_000_000:
        raise ValueError(f"{label} must be a nonempty bounded string")
    return value


def shape(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"{label} requires exactly: {', '.join(keys)}")


def validate_spec(spec):
    shape(spec, ("version", "name", "question", "baseline", "search_evaluator", "final_evaluator",
                 "search_seeds", "final_seeds", "rubrics", "direction", "budget", "timeout_seconds"), "task")
    if type(spec["version"]) is not int or spec["version"] != 1:
        raise ValueError("Only task version 1 is supported")
    for key in ("name", "question", "baseline", "search_evaluator", "final_evaluator"):
        text(spec[key], key)
    for key in ("search_seeds", "final_seeds"):
        values = spec[key]
        if not isinstance(values, list) or not values or any(type(v) is not int for v in values):
            raise ValueError(f"{key} must contain integer seeds")
        if len(set(values)) != len(values):
            raise ValueError(f"{key} must contain unique seeds")
    if set(spec["search_seeds"]) & set(spec["final_seeds"]):
        raise ValueError("Search and final seeds must be disjoint")
    rubrics = spec["rubrics"]
    if not isinstance(rubrics, dict) or not rubrics:
        raise ValueError("rubrics must be a nonempty id:description map")
    for key, value in rubrics.items():
        text(key, "rubric id")
        text(value, "rubric description")
    if spec["direction"] not in ("maximize", "minimize"):
        raise ValueError("direction must be maximize or minimize")
    keys = ("cycles", "agent_calls", "search_evaluations", "final_evaluations")
    shape(spec["budget"], keys, "budget")
    if any(type(value) is not int or value < 0 for value in spec["budget"].values()):
        raise ValueError("Budgets must be nonnegative integers")
    if not finite(spec["timeout_seconds"]) or spec["timeout_seconds"] <= 0:
        raise ValueError("timeout_seconds must be positive and finite")
    return spec


def validate_idea(idea, rubric_ids):
    shape(idea, ("title", "hypothesis", "falsification", "plan", "rubric_ids"), "idea")
    for key in ("title", "hypothesis", "falsification"):
        text(idea[key], key)
    if not isinstance(idea["plan"], list) or not idea["plan"]:
        raise ValueError("idea.plan must be a nonempty list")
    for item in idea["plan"]:
        text(item, "plan item")
    ids = idea["rubric_ids"]
    if (not isinstance(ids, list) or not ids or any(not isinstance(i, str) for i in ids)
            or len(set(ids)) != len(ids) or not set(ids) <= set(rubric_ids)):
        raise ValueError("idea.rubric_ids must name unique task rubrics")
    return idea


def validate_implementation(result):
    shape(result, ("source",), "implementation")
    text(result["source"], "source")
    try:
        compile(result["source"], "candidate.py", "exec")
    except SyntaxError as exc:
        raise ValueError(f"Invalid candidate Python source: {exc}") from exc
    return result


def validate_review(result):
    shape(result, ("accepted", "rationale"), "review")
    if type(result["accepted"]) is not bool:
        raise ValueError("review.accepted must be Boolean")
    text(result["rationale"], "review rationale")
    return result


def validate_evaluation(result, rubric_ids):
    shape(result, ("correct", "score", "rubrics", "metrics"), "evaluation")
    if type(result["correct"]) is not bool or not finite(result["score"]):
        raise ValueError("Evaluation requires Boolean correct and finite numeric score")
    if not isinstance(result["rubrics"], dict) or set(result["rubrics"]) != set(rubric_ids):
        raise ValueError("Evaluation must report every task rubric exactly once")
    if any(type(value) is not bool for value in result["rubrics"].values()):
        raise ValueError("Rubric results must be Boolean")
    if not isinstance(result["metrics"], dict) or any(
        not isinstance(key, str) or not key or not finite(value) for key, value in result["metrics"].items()
    ):
        raise ValueError("Metrics must map names to finite numbers")
    return result
