"""Controlled first-letter probe experiment on a single frozen LM and SAE.

The only fitted quantities are two univariate least-squares slopes per feature.
Selection uses natural activations on development prompts. Evaluation edits the
same decoder direction and scores the same prompts for both predictors.
"""

import json
import math
from time import monotonic

import numpy as np

from .contracts import finite
from .lab_protocol import digest


_STABILITY_LIMIT = 0.25
_MIN_MAE = 1e-9
_MIN_SD = 1e-6


def _settings(config):
    allowed = {"seed", "n_per_group", "bootstrap", "epsilon", "analysis_mode"}
    if not isinstance(config, dict) or config.keys() - allowed:
        raise ValueError("Unexpected experiment settings")
    mode = config.get("analysis_mode", "joint")
    if mode not in ("joint", "full"):
        raise ValueError("Invalid analysis_mode")
    settings = {}
    for key, default, lo, hi in (("seed", 42, 0, 2**32 - 1), ("n_per_group", 32, 16, 32),
                                 ("bootstrap", 2000, 1000, 10000)):
        value = config.get(key, default)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"Invalid {key}")
        settings[key] = value
    epsilon = config.get("epsilon", 0.10)
    if not finite(epsilon) or not 0.01 <= epsilon <= 0.5:
        raise ValueError("Invalid epsilon")
    return dict(settings, epsilon=float(epsilon), analysis_mode=mode)


def _split(backend, config):
    rows = backend.examples(config["seed"])
    n = config["n_per_group"]
    for key in ("id", "word", "prompt"):
        if any(r.get(key) is None for r in rows):
            raise ValueError(f"Missing {key}")
        values = [str(r[key]).strip().casefold() for r in rows]
        if not all(values) or len(set(values)) != len(values):
            raise ValueError(f"Empty or repeated {key}")
    groups = sorted({r["group"] for r in rows})
    if len(groups) != 4:
        raise ValueError("Expected four answer-by-length strata")
    by_label = {"A": [], "B": []}
    rng = np.random.default_rng(config["seed"])
    fit, holdout = [], []
    for group in groups:
        block = sorted((r for r in rows if r["group"] == group), key=lambda r: r["id"])
        label = block[0]["label"]
        if label not in by_label or any(r["label"] != label for r in block) or len(block) < 2 * n:
            raise ValueError("Invalid stratum or insufficient distinct prompts")
        lengths = {r.get("token_count") for r in block}
        if len(lengths) != 1:
            raise ValueError("Prompt lengths differ within a stratum")
        by_label[label].append(lengths.pop())
        rng.shuffle(block)
        fit.extend(block[:n])
        holdout.extend(block[-n:])
    lengths = set(by_label["A"])
    if (len(by_label["A"]) != 2 or lengths != set(by_label["B"])
            or (lengths != {None} and (len(lengths) != 2 or None in lengths))):
        raise ValueError("Expected both length strata for each answer")
    return fit, holdout


def _stats(x, y, n):
    """Within-cell OLS fits a common slope with a distinct intercept per stratum."""
    def products(a, b):
        return (a * b[:, None]).sum(axis=0), (a * a).sum(axis=0)

    xy, xx = products(x - x.mean(axis=0), y - y.mean())
    a, b = x.reshape(4, n, -1), y.reshape(4, n)
    wxy, wxx = products((a - a.mean(axis=1, keepdims=True)).reshape(x.shape),
                        (b - b.mean(axis=1, keepdims=True)).reshape(y.shape))
    active = (a > 0).sum(axis=1)
    varying = a.std(axis=1) > _MIN_SD
    eligible = ((active >= 3) & varying).all(axis=0)
    return xy, xx, wxy, wxx, active, eligible


def _slopes(estimator, stats):
    xy, xx, wxy, wxx = stats
    pooled, within = estimator(*stats)
    if any(not finite(value) or not math.isclose(value, ref, rel_tol=1e-8, abs_tol=1e-10)
           for value, ref in ((pooled, xy / xx), (within, wxy / wxx))):
        raise ValueError("Estimator disagrees with registered OLS slopes")
    return pooled, within


def _select(x, y, config, estimator):
    xy, xx, wxy, wxx, active, eligible = _stats(x, y, config["n_per_group"])
    candidates = np.flatnonzero(eligible)
    ranked = candidates[np.argsort(-np.abs(xy[candidates] / xx[candidates]), kind="stable")]
    features = []
    for j in ranked[:4]:
        stats = [float(a[j]) for a in (xy, xx, wxy, wxx)]
        pooled, within = _slopes(estimator, stats)
        features.append(dict(id=int(j), pooled=pooled, within=within, sd=float(x[:, j].std(ddof=1)),
                             active=active[:, j].tolist(), stats=stats))
    ranking = [dict(id=int(j), pooled=float(xy[j] / xx[j]), active=active[:, j].tolist()) for j in ranked]
    return features, ranking


def _derivative(estimator, plus, minus, step):
    expected = (plus - minus) / (2 * step)
    if not hasattr(estimator, "effect"):
        return expected
    observed = [estimator.effect(float(p), float(m), step) for p, m in zip(plus, minus, strict=True)]
    if not all(map(finite, observed)) or not np.allclose(observed, expected, atol=1e-10, rtol=1e-8):
        raise ValueError("Estimator disagrees with the registered central difference")
    return np.asarray(observed)


def _interval(losses, config):
    """Keep both estimators and all interventions on a prompt together."""
    n = config["n_per_group"]
    rng = np.random.default_rng([config["seed"], 1])
    totals = np.zeros((config["bootstrap"], 2))
    for block in losses.reshape(4, n, 2):
        draw = rng.integers(0, n, size=(config["bootstrap"], n))
        totals += block[draw].mean(axis=1) / 4
    if (totals[:, 0] <= _MIN_MAE).any():
        return None
    return np.quantile(1.0 - totals[:, 1] / totals[:, 0], [0.025, 0.975]).tolist()


def _intervene(feature, config, groups, baseline, estimator, measure):
    """Compare both predicted changes to each observed change in logit contrast."""
    step = feature["sd"] * config["epsilon"]
    slope = np.array([feature["pooled"], feature["within"]])
    edits, errors, derivatives = [], [], []
    for divisor in (1, 2):
        h = step / divisor
        pair = []
        for sign in (1, -1):
            delta = sign * h
            dose = ("+" if sign > 0 else "−") + ("ε" if divisor == 1 else "ε/2")
            edited, _ = measure(f"方向 {feature['id']} · {dose}", feature=feature["id"], delta=delta)
            pair.append(edited)
            errors.append(np.abs((edited - baseline)[:, None] - slope * delta))
            edits.append(dict(delta=delta, scores=edited.tolist()))
        derivatives.append(_derivative(estimator, *pair, h))
    full, half = derivatives
    difference = np.abs(full - half)
    scale = np.abs(half)
    # _split groups prompts contiguously. Keep unresolved cells explicit in JSON.
    cell_stability = {
        name: float(diff / denom) if denom > 0 else None
        for name, diff, denom in zip(groups, difference.reshape(4, -1).mean(axis=1),
                                     scale.reshape(4, -1).mean(axis=1), strict=True)
    }
    if config["analysis_mode"] == "full":
        stability = None if None in cell_stability.values() else max(cell_stability.values())
        loss = np.mean(errors[:2], axis=0)
    else:
        stability = float(difference.mean() / max(float(scale.mean()), 1e-6))
        loss = np.mean(errors, axis=0)
    observed = dict(id=feature["id"], edits=edits, stability=stability, cell_stability=cell_stability,
                    pooled_mae=float(loss[:, 0].mean()), within_mae=float(loss[:, 1].mean()),
                    mean_abs_derivative=float(scale.mean()))
    return observed, loss, np.mean(errors[2:], axis=0)


def _check_selection(selection, split, config, metadata, estimator):
    # Existing receipts predate explicit analysis modes and always used both doses.
    frozen = {"analysis_mode": "joint", **selection.get("config", {})}
    if (selection.get("split") != split or frozen != config
            or selection.get("metadata") != metadata
            or digest({k: v for k, v in selection.items() if k != "digest"}) != selection.get("digest")
            or not selection.get("valid")):
        raise ValueError("Invalid pilot or changed experiment inputs")
    features = selection["features"]
    if len(features) != 4 or len({f["id"] for f in features}) != 4:
        raise ValueError("Expected four frozen directions")
    for f in features:
        if _slopes(estimator, f["stats"]) != (f["pooled"], f["within"]):
            raise ValueError("Frozen estimator changed")
    return features


def _evaluate(backend, config, estimator, emit, selection):
    pilot_run = selection is None
    fit, held_out = _split(backend, config)
    split = digest([fit, held_out])
    metadata = json.loads(json.dumps(backend.metadata, allow_nan=False))
    rows = fit if pilot_run else held_out
    calls, total = 0, 5 if pilot_run else 17
    stage = "预试" if pilot_run else "留出评估"

    def measure(message, **kwargs):
        nonlocal calls
        emit(f"{stage} · {message}", completed=calls, total=total)
        start = monotonic()
        scores, activations = backend.measure(rows, **kwargs)
        calls += 1
        if monotonic() - start > 30:
            raise TimeoutError("Measurement exceeded 30 seconds")
        scores = np.asarray(scores, dtype=float)
        if scores.shape != (len(rows),) or not np.isfinite(scores).all():
            raise ValueError("Expected one finite logit difference per prompt")
        return scores, activations

    if not pilot_run:
        features = _check_selection(selection, split, config, metadata, estimator)

    baseline, x = measure("零编辑基线")
    x = np.asarray(x, dtype=float)
    if (x.ndim != 2 or len(x) != len(rows) or not x.shape[1]
            or not np.isfinite(x).all() or (x < 0).any()):
        raise ValueError("Invalid natural activations")
    data = dict(rows=rows, baseline=baseline.tolist(), interventions=[])
    if pilot_run:
        features, ranking = _select(x, baseline, config, estimator)
        data["eligible_ranking"] = ranking
        selection = dict(split=split, metadata=metadata, config=config, features=features, eligible=len(ranking))
    warnings = []
    accuracy = float(np.mean([v > 0 if r["label"] == "A" else v < 0
                              for v, r in zip(baseline, rows, strict=True)]))
    if accuracy <= 0.5:
        warnings.append("零编辑 A/B 二选一准确率未超过 50%。")
    if len(features) < 4:
        warnings.append("各分层均有足够激活和变异的方向不足四个。")
        chosen = []
    else:
        chosen = features[:1] if pilot_run else features
    # Retain the relevant natural activations and diagnostics for both splits.
    data["activations"] = {str(f["id"]): x[:, f["id"]].tolist() for f in features}
    diagnostics = json.loads(json.dumps(getattr(backend, "last_diagnostics", {}), allow_nan=False))
    groups = [r["group"] for r in rows[::config["n_per_group"]]]
    losses, half_losses, disagreement = [], [], []
    for f in chosen:
        obs, loss, half_loss = _intervene(f, config, groups, baseline, estimator, measure)
        cells = x[:, f["id"]].reshape(4, config["n_per_group"])
        obs["active"] = (cells > 0).sum(axis=1).tolist()
        if (cells.std(axis=1) <= _MIN_SD).any():
            warnings.append(f"方向 {f['id']} 在部分分层没有足够的自然激活变异。")
        if obs["mean_abs_derivative"] <= 1e-6:
            warnings.append(f"方向 {f['id']} 的半步长编辑未检测到可分辨的一阶响应。")
        if obs["stability"] is None:
            warnings.append(f"方向 {f['id']} 部分分层的半步长导数均为零，无法判定稳定性。")
        disagreement.append(obs["stability"])
        losses.append(loss)
        half_losses.append(half_loss)
        data["interventions"].append(obs)
    stability = max(disagreement) if disagreement and None not in disagreement else None
    if stability is not None and stability > _STABILITY_LIMIT:
        warnings.append("两种步长的中心差分相对偏差超过 25%，局部线性不足。")
    pooled = within = reduction = ci = None
    sensitivity = dict(pooled_mae=None, within_mae=None, reduction=None)
    if losses:
        hp, hw = map(float, np.mean(half_losses, axis=(0, 1)))
        sensitivity.update(pooled_mae=hp, within_mae=hw, reduction=1 - hw / hp if hp > _MIN_MAE else None)
        per_prompt = np.mean(losses, axis=0)
        pooled, within = map(float, per_prompt.mean(axis=0))
        if pooled <= _MIN_MAE:
            warnings.append("合并探针误差接近零，降幅无定义。")
        else:
            reduction = 1.0 - within / pooled
            if not pilot_run:
                ci = _interval(per_prompt, config)
                if ci is None:
                    warnings.append("重采样中出现接近零的合并探针误差。")
    verdict = "pilot" if pilot_run else "inconclusive"
    if pilot_run:
        selection["valid"] = not warnings
        selection["digest"] = digest(selection)
    elif ci and not warnings:
        if ci[0] >= 0.5:
            verdict = "supported"
        elif ci[1] < 0.5:
            verdict = "not_supported"
    # Show the whole selection before approval, separately from measured effects.
    metrics = [{k: run[k] for k in ("id", "pooled_mae", "within_mae", "stability", "cell_stability")}
               for run in data["interventions"]]
    summary = dict(n=len(rows), groups=4, eligible=selection["eligible"],
                   analysis_mode=config["analysis_mode"], sensitivity=sensitivity,
                   selected=[f["id"] for f in features], by_direction=metrics,
                   directions=[f["id"] for f in chosen], accuracy=accuracy, diagnostics=diagnostics,
                   pooled_mae=pooled, within_mae=within, reduction=reduction, ci=ci, stability=stability,
                   stability_limit=_STABILITY_LIMIT, valid=not warnings, warnings=warnings,
                   verdict=verdict, calls=calls)
    emit(f"{stage} · 完成 {calls} 批测量", completed=calls, total=total)
    return dict(summary=summary, selection=selection, data=data)


def pilot(backend, config, estimator, emit):
    """Fit on development prompts and screen the highest-ranked feature only."""
    return _evaluate(backend, _settings(config), estimator, emit, None)


def final(backend, config, estimator, selection, emit):
    """Apply the sealed selection without using held-out activations for fitting."""
    if not isinstance(selection, dict):
        raise ValueError("Final evaluation requires a sealed pilot")
    return _evaluate(backend, _settings(config), estimator, emit, selection)
