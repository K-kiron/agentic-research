"""Closed contracts for a paired measurement program and its independent scorer."""

from decimal import Decimal
from random import Random
from statistics import fmean, quantiles

from .contracts import finite, shape, strict_loads
from .experiment_statistics import paired_test


_PLAN_FIELDS = ("hypothesis", "method", "controls", "limits", "metric", "unit",
                "direction", "threshold", "samples", "parameters")
_IO_BYTES = 64 * 1024
_MAX_NUMBER = 1e100  # Leave headroom for differences, sums and interpolation.


def _text(value, name, limit=3000):
    if not isinstance(value, str) or len(value) > limit or not value.strip() or "\0" in value:
        raise ValueError(f"Expected nonempty {name} up to {limit} characters")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError(f"Invalid Unicode in {name}") from None
    return value


def _number(value):
    return finite(value) and abs(value) <= _MAX_NUMBER


def _validate_plan(plan):
    specified = isinstance(plan, dict) and "analysis" in plan
    shape(plan, _PLAN_FIELDS + (("analysis",) if specified else ()), "experiment plan")
    for name in ("hypothesis", "method", "controls", "limits"):
        _text(plan[name], name)
    for name in ("metric", "unit"):
        _text(plan[name], name, 160)
    if plan["direction"] not in ("lower", "higher"):
        raise ValueError("Set direction to lower or higher")
    if not _number(plan["threshold"]) or plan["threshold"] < 0:
        raise ValueError("Expected a nonnegative, bounded absolute threshold")
    if specified:
        spec = plan["analysis"]
        shape(spec, ("test", "unit", "rationale"), "statistical analysis")
        _text(spec["unit"], "independent sampling unit", 500)
        _text(spec["rationale"], "test rationale")
        if spec["test"] not in ("paired_bootstrap", "paired_t", "sign", "mcnemar"):
            raise ValueError("Unsupported statistical test")
        if spec["test"] in ("sign", "mcnemar") and plan["threshold"] != 0:
            raise ValueError("Direction tests require a zero threshold")
    if type(plan["samples"]) is not int or not 8 <= plan["samples"] <= 64:
        raise ValueError("Expected 8 to 64 paired samples per split")
    params = plan["parameters"]
    if not isinstance(params, dict) or len(params) > 32:
        raise ValueError("Expected at most 32 named parameters")
    for key, value in params.items():
        _text(key, "parameter name", 64)
        if isinstance(value, str):
            _text(value, "parameter value", 512)
        elif not isinstance(value, bool) and not _number(value):
            raise ValueError("Parameters must be bounded numbers, booleans or short strings")


def design(answer):
    """Reject unsupported questions before requesting a program."""
    if not isinstance(answer, dict) or answer.get("applicable") is not True:
        raise ValueError("No applicable experiment design for this runtime")
    plan = dict(answer)
    del plan["applicable"]
    _validate_plan(plan)
    plan["parameters"] = dict(plan["parameters"])
    if "analysis" in plan:
        plan["analysis"] = dict(plan["analysis"])
    return plan


def _payload(value, label):
    value = _text(value, label, _IO_BYTES)
    if len(value.encode("utf-8")) > _IO_BYTES:
        raise ValueError(f"{label} exceeds 64 KiB")
    return value


def source(answer):
    """Preserve the submitted bytes. Only the isolated runtime parses Python."""
    shape(answer, ("source",), "program")
    code = _payload(answer["source"], "source")
    if code.lstrip().startswith("```"):
        raise ValueError("Return raw Python in source without Markdown fences")
    return code


def review(answer):
    shape(answer, ("analysis", "next_step"), "development review")
    return {name: _text(value, name) for name, value in answer.items()}


def analysis(answer):
    shape(answer, ("finding", "limitations", "next_step"), "experiment analysis")
    return {name: _text(value, name) for name, value in answer.items()}


def _pairs(stdout, seeds):
    try:
        result = strict_loads(_payload(stdout, "stdout"))
    except (ValueError, RecursionError):
        # Parser exceptions may echo model-controlled data into the next prompt.
        raise ValueError("Print one valid JSON object with unique keys on stdout, at most 64 KiB") from None
    shape(result, ("observations",), "program output")
    rows = result["observations"]
    if not isinstance(rows, list) or len(rows) != len(seeds):
        raise ValueError("Expected one observation per assigned seed")
    pairs = {}
    for row in rows:
        shape(row, ("seed", "baseline", "candidate"), "observation")
        seed = row["seed"]
        if type(seed) is not int or seed not in seeds or seed in pairs:
            raise ValueError("Report each assigned integer seed exactly once")
        if not _number(row["baseline"]) or not _number(row["candidate"]):
            raise ValueError("Expected finite paired measurements with magnitude at most 1e100")
        pairs[seed] = (row["baseline"], row["candidate"])
    return [pairs[seed] for seed in sorted(seeds)]


def _interval(differences):
    # Draw whole seed pairs from a stable order, independently of model code or global RNG state.
    rng = Random(42)
    n = len(differences)
    draws = [sum(rng.choices(differences, k=n)) / n for _ in range(2000)]
    cuts = quantiles(draws, n=40, method="inclusive")
    return [float(cuts[0]), float(cuts[-1])]


def score(stdout, plan, seeds, *, final):
    """Score raw pairs in the registered unit. A positive effect always favors the candidate."""
    _validate_plan(plan)
    if type(final) is not bool:
        raise ValueError("Specify whether this is the final evaluation")
    if (not isinstance(seeds, list) or len(seeds) != plan["samples"] or
            any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds)):
        raise ValueError("Expected the registered number of distinct integer seeds")

    pairs = _pairs(stdout, seeds)
    test = plan.get("analysis", {}).get("test")
    if test == "mcnemar" and any(x not in (0, 1) for pair in pairs for x in pair):
        raise ValueError("McNemar requires binary measurements (0 or 1) in both arms")
    baseline, candidate = zip(*pairs, strict=True)
    sign = 1 if plan["direction"] == "higher" else -1
    # Keep decimal differences through interpolation. Binary rounding can turn
    # an exact threshold match (e.g. 0.3 - 0.2) into an apparent rejection.
    differences = [sign * (Decimal(str(y)) - Decimal(str(x))) for x, y in pairs]
    summary = dict(n=len(pairs), baseline=fmean(baseline), candidate=fmean(candidate),
                   effect=float(sum(differences) / len(pairs)), ci=None, verdict="pilot")
    # Historical plans retain the exact original summary schema on resume.
    if test:
        summary.update(paired_test(test, differences, plan["threshold"], final))
        if test != "paired_bootstrap":
            return summary
    if final:
        ci = _interval(differences)
        threshold = plan["threshold"]
        if ci[0] > 0 and ci[0] >= threshold:
            verdict = "supported"
        elif ci[1] <= 0 or ci[1] < threshold:
            verdict = "not_supported"
        else:
            verdict = "inconclusive"
        summary.update(ci=ci, verdict=verdict)
    return summary
