"""Paired tests for 8–64 independent units. All decisions stay on the host."""

from decimal import Decimal
from math import comb, exp, fsum, lgamma, log, log1p
from statistics import stdev


def _bisect(increasing, target, high):
    low = 0.0
    for _ in range(60):
        mid = (low + high) / 2
        if increasing(mid) < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def _t_probability(t, df):
    """Two-sided Student tail I_x(df/2, 1/2) at x = df / (df + t²)."""
    a, b = df / 2, 0.5
    square = t * t
    x = df / (df + square)
    # Evaluate the complementary integral near the center to keep x <= 0.9.
    complement = x > 0.9
    if complement:
        a, b = b, a
        x = square / (df + square)
    if x == 0:
        return 1.0 if complement else 0.0
    # Positive series for the regularized incomplete beta (Euler transform).
    # The term ratio falls below 0.9 for this range of degrees of freedom.
    total = term = 1 / a
    for i in range(1000):
        term *= x * (a + b + i) / (a + 1 + i)
        if total + term == total:
            break
        total += term
    else:
        raise ValueError("Student tail did not converge")
    log_scale = a * log(x) + b * log1p(-x) + lgamma(a + b) - lgamma(a) - lgamma(b)
    tail = total * exp(log_scale)
    return 1 - tail if complement else tail


def _t_test(differences, threshold, alpha):
    n = len(differences)
    mean = sum(differences) / n
    error = stdev(differences) / Decimal(n).sqrt()
    if not error:
        return dict(reason="zero_variance", verdict="inconclusive")
    delta = mean - Decimal(str(threshold))
    p = _t_probability(float(delta / error), n - 1)
    # With df >= 7 and alpha >= .01 the two-sided critical value is below 4.
    critical = _bisect(lambda t: -_t_probability(t, n - 1), -alpha, 4.0)
    margin = error * Decimal(str(critical))
    return dict(p_value=p, ci=[float(mean - margin), float(mean + margin)],
                verdict=_verdict(p, delta > 0, alpha))


def _binomial_lower(k, n, alpha):
    """Lower Clopper-Pearson endpoint by inversion of P(X >= k)."""
    if k == 0:
        return 0.0

    def tail(p):
        return fsum(comb(n, i) * p**i * (1-p)**(n-i) for i in range(k, n+1))

    return _bisect(tail, alpha / 2, 1.0)


def _verdict(p, favorable, alpha):
    if p > alpha:
        return "inconclusive"
    return "supported" if favorable else "not_supported"


def paired_test(test, differences, threshold, final, *, alpha=0.05):
    """Keep descriptive mean changes separate from conditional win inference."""
    n = len(differences)
    result = dict(test=test, alpha=alpha, estimand="mean_improvement", effective_n=n, p_value=None)
    if test == "paired_bootstrap":
        return result
    if test == "paired_t":
        if final:
            result.update(_t_test(differences, threshold, alpha))
        return result
    if test not in ("sign", "mcnemar"):
        raise ValueError("Unsupported statistical test")
    # The exact McNemar and sign tests both condition on discordant pairs.
    wins = sum(d > 0 for d in differences)
    losses = sum(d < 0 for d in differences)
    total = wins + losses
    result.update(estimand="conditional_win_probability", wins=wins, losses=losses,
                  ties=n-total, effective_n=total, win_rate=wins/total if total else None, win_ci=None)
    if final:
        if not total:
            return dict(result, verdict="inconclusive", reason="all_ties")
        tail = sum(comb(total, k) for k in range(min(wins, losses) + 1))
        p = min(1.0, 2 * tail / 2**total)
        result.update(p_value=p, verdict=_verdict(p, wins > losses, alpha),
                      win_ci=[_binomial_lower(wins, total, alpha), 1 - _binomial_lower(losses, total, alpha)])
    return result
