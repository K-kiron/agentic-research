"""Verify sealed paired observations without opening an executor or changing a study."""

from hashlib import sha256

from . import experiment_contract as contract
from .experiment_evidence import verified_final
from .isolated_lab import _protocol
from .study import Study
from .workspace_lab import digest


def _historical_check(plan, run):
    """Recover a second draw count only where the old structured fields are unambiguous."""
    spec = plan.get("analysis", {})
    parameters = plan["parameters"]
    draws = parameters.get("bootstrap_resamples")
    measurement = contract.measurement_parameters(parameters)
    if (spec.get("test") != "paired_bootstrap"
            or type(draws) is not int or not 1000 <= draws <= 50000 or draws == 2000
            or parameters.get("alpha", 0.05) != 0.05
            or parameters.keys() - measurement.keys() - {"bootstrap_resamples", "alpha"}):
        return None
    # Never reinterpret arbitrary PI prose as configuration or modify the original protocol.
    check = dict(test="paired_bootstrap", alpha=0.05, resamples=draws, seed=42)
    analysis = dict(spec, alpha=0.05, resamples=2000, seed=42, sensitivity=check, rule="require_agreement")
    overlay = dict(plan, analysis=analysis, parameters=measurement)
    result = contract.score(run["stdout"], overlay, run["inputs"]["seeds"], final=True)
    if any(result["primary"][key] != value for key, value in run["summary"].items()):
        raise ValueError("The historical primary result was not reproduced")
    return result


def review(store):
    """Return an aggregate receipt. The client cannot supply a method, file or alternate observations."""
    state = store.snapshot()
    run = verified_final(Study(store.root / "study"), state)
    lab = state["lab"]
    plan = lab["plan"]
    summary = run["summary"]
    if "sensitivity" in plan.get("analysis", {}):
        mode = "registered"
        note = "已用同一份封存观测按批准的方案复算。主检验、复核和综合判定均与原记录一致。"
    elif result := _historical_check(plan, run):
        mode = "retrospective"
        summary = result
        note = ("旧版主分析固定为 2,000 次。按原参数 bootstrap_resamples 补算第二个区间，"
                "沿用随机种子 42。此处按分歧时证据不足展示，属于回溯核验，不改写原判定。")
    else:
        mode = "original_only"
        note = "原判定复算一致。旧方案没有可明确还原的第二组统计参数，仅核对原分析。"
    return dict(mode=mode, note=note, summary=summary, metric=plan["metric"], unit=plan["unit"],
                protocol_sha256=digest(_protocol(lab)), observations_sha256=sha256(run["stdout"].encode()).hexdigest())
