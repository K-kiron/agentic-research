"""Paired A–E comparisons. Proposals, judges and repeated seeds are not independent tasks."""

from collections import Counter, defaultdict
from itertools import combinations, combinations_with_replacement, product
from math import factorial, fsum, prod
from statistics import fmean

from .contracts import finite, text


ARMS = "ABCDE"
DIMENSIONS = ("importance", "novelty", "nonobvious", "information", "feasibility")
PAIRS = ("B-A", "C-A", "D-B", "D-C", "D-A", "E-D", "E-A")
POOLS = ("plain_pool", "spark_pool")
METRICS = ("blind", "percentile", "delta_pp")
_EPS = 1e-12


def _sign(d):
    return int(d > _EPS) - int(d < -_EPS)


def _percentile(key, scores):
    # Midrank among the other five options, even if several proposals name the same option.
    return 100 * fmean((1 + _sign(scores[key] - value)) / 2
                       for other, value in scores.items() if other != key)


def _weights(n):
    """Exact cluster bootstrap. Count multiplicities of identical resamples of up to six domains."""
    for indices in combinations_with_replacement(range(n), n):
        counts = Counter(indices)
        multiplicity = factorial(n) // prod(factorial(c) for c in counts.values())
        yield tuple(counts[i] for i in range(n)), multiplicity


def _paired(diffs, clusters, weights):
    """Resample whole domains. Both datasets in a domain always move or flip together."""
    totals = [fsum(diffs[i] for i in group) for group in clusters]
    observed = abs(fsum(totals))
    n = len(totals)
    extreme = sum(abs(fsum(x * s for x, s in zip(totals, signs))) >= observed - _EPS
                  for signs in product((-1, 1), repeat=n))
    samples = []
    for counts, multiplicity in weights:
        size = sum(c * len(g) for c, g in zip(counts, clusters))
        samples.append((fsum(x * c for x, c in zip(totals, counts)) / size, multiplicity))
    samples.sort()
    ci = []
    total = 0
    for value, count in samples:
        total += count
        while len(ci) < 2 and total * 40 >= (1, 39)[len(ci)] * n**n:
            ci.append(value)
    signs = Counter(map(_sign, diffs))
    return {"mean": fmean(diffs), "ci95": ci, "sign_flip_p": extreme / 2**n,
            "wins": signs[1], "ties": signs[0], "losses": signs[-1]}


def _review_scores(reviews):
    if len(reviews) != 4:
        raise ValueError("Each block requires four blind reviews")
    for review in reviews:
        text(review["model"], "review model")
        rows = review["scores"]
        if len(rows) != 6 or any(len(row) != 5 or any(type(x) is not int or not 1 <= x <= 5 for x in row)
                                 for row in rows):
            raise ValueError("Expected six proposals with five integer ratings from 1 through 5")
    return [[fmean(row) for row in r["scores"]] for r in reviews]


def _attach_outcomes(row, cards):
    """Index by protocol ID, even when both generators propose the same intervention."""
    protocols = [p["protocol_id"] for p in row["proposals"]]
    final = row["final"]
    scores = final["scores"]
    if (len(scores) != 6 or not set(protocols) <= set(scores)
            or any(len(set(protocols[start:start + 3])) != 3 for start in (0, 3))):
        raise ValueError("Expected six final protocols and three distinct choices per generator")
    if any(not finite(s) or not 0 <= s <= 1 for s in [final["baseline"], *scores.values()]):
        raise ValueError("Final scores must be bounded by zero and one")
    for card, key in zip(cards, protocols, strict=True):
        card.update(protocol=key, percentile=_percentile(key, scores),
                    delta_pp=(scores[key] - final["baseline"]) * 100)
    return {"protocol_overlap": len(set(protocols[:3]) & set(protocols[3:])),
            "metric": final.get("metric", row.get("objective", "higher is better"))}


def _block(row, arms, metrics):
    """Remap frozen proposal indices to their matched reviewer and outcome records."""
    reviews, choices = row["reviews"], row["choices"]
    if len(row["proposals"]) != 6 or set(choices) != set(arms) or any(
            type(i) is not int or i not in (range(3) if arm in "AC" else range(3, 6))
            for arm, i in choices.items()):
        raise ValueError("Invalid arm or generator pool")
    means = _review_scores(reviews)
    models = sorted({r["model"] for r in reviews})
    cards = []
    for i in range(6):
        dimensions = {name: fmean(r["scores"][i][j] for r in reviews) for j, name in enumerate(DIMENSIONS)}
        by_model = {model: fmean(m[i] for m, r in zip(means, reviews) if r["model"] == model)
                    for model in models}
        cards.append({"blind": fmean(dimensions.values()), "dimensions": dimensions, "by_model": by_model})
    extra = _attach_outcomes(row, cards) if "E" in arms else {"metric": "blind"}
    selected = {arm: cards[choices[arm]] for arm in arms}
    for name, group in zip(POOLS, (cards[:3], cards[3:])):
        selected[name] = {k: fmean(c[k] for c in group) for k in metrics}
        selected[name]["by_model"] = {m: fmean(c["by_model"][m] for c in group) for m in models}
    return {"id": text(row["id"], "block ID"), "domain": text(row["domain"], "domain"),
            "choices": choices, "arms": selected, **extra,
            "pairwise_review_mad": fmean(abs(x - y) for a, b in combinations(means, 2) for x, y in zip(a, b))}


def _contrast(values):
    a, b, c, d = (values[x] for x in "ABCD")
    return {**{p: values[p[0]] - values[p[2]] for p in PAIRS if p[0] in values},
            "generation": ((b - a) + (d - c)) / 2,
            "selection": ((c - a) + (d - b)) / 2,
            "interaction": (d - c) - (b - a),
            "pool": values["spark_pool"] - values["plain_pool"]}


def analyze(rows):
    """Score paired A–E blocks on blind ratings and real held-out measurements."""
    return _analyze(rows, ARMS, METRICS)


def analyze_open(rows):
    """Compare free-form ideas on A–D only. Route placeholders carry no performance information."""
    return _analyze(rows, "ABCD", ("blind",))


def _analyze(rows, labels, metrics):
    blocks = sorted((_block(row, labels, metrics) for row in rows), key=lambda b: b["id"])
    if not blocks or len({b["id"] for b in blocks}) != len(blocks):
        raise ValueError("Expected at least one block and distinct block IDs")
    models = sorted(blocks[0]["arms"]["A"]["by_model"])
    groups = defaultdict(list)
    for i, b in enumerate(blocks):
        if sorted(b["arms"]["A"]["by_model"]) != models:
            raise ValueError("Reviewer model set changed between blocks")
        groups[b["domain"]].append(i)
    if len(groups) > 6:
        raise ValueError("Exact enumeration is scoped to the six benchmark domains")
    clusters = list(groups.values())
    weights = list(_weights(len(clusters)))

    arms = {}
    for key in (*labels, *POOLS):
        vals = [block["arms"][key] for block in blocks]
        arms[key] = {m: fmean(v[m] for v in vals) for m in metrics}
        arms[key]["by_model"] = {m: fmean(v["by_model"][m] for v in vals) for m in models}
        if key in labels:
            arms[key]["dimensions"] = {d: fmean(v["dimensions"][d] for v in vals) for d in DIMENSIONS}
            if "E" in labels:
                arms[key]["wins_over_baseline"] = sum(_sign(v["delta_pp"]) > 0 for v in vals)

    contrasts = defaultdict(dict)
    for metric in metrics:
        diffs = [_contrast({key: val[metric] for key, val in b["arms"].items()}) for b in blocks]
        for name in diffs[0]:
            contrasts[name][metric] = _paired([d[name] for d in diffs], clusters, weights)
    for name in contrasts:
        contrasts[name]["by_model"] = {}
    for model in models:
        for name, value in _contrast({k: v["by_model"][model] for k, v in arms.items()}).items():
            contrasts[name]["by_model"][model] = value
    domains = {}
    for domain, idx in groups.items():
        domains[domain] = {"metric": blocks[idx[0]]["metric"], "n": len(idx),
                           "arms": {a: {m: fmean(blocks[i]["arms"][a][m] for i in idx) for m in metrics}
                                    for a in labels}}
    overlap = {}
    agreement = {"pairwise_review_mad": fmean(b["pairwise_review_mad"] for b in blocks)}
    if "E" in labels:
        agreement["mean_shared_protocols"] = fmean(b["protocol_overlap"] for b in blocks)
    for a, b in combinations(labels, 2):
        pair = {"same_card": sum(x["choices"][a] == x["choices"][b] for x in blocks)}
        if "E" in labels:
            pair["same_protocol"] = sum(x["arms"][a]["protocol"] == x["arms"][b]["protocol"] for x in blocks)
        overlap[f"{a}-{b}"] = pair
    return {"n": len(blocks), "arms": arms, "contrasts": dict(contrasts), "domains": domains,
            "agreement": agreement, "overlap": overlap, "blocks": blocks}


def render_summary(stats):
    """English report with full-pool and selected-arm contrasts."""
    n = stats["n"]
    measured = "E" in stats["arms"]
    labels = ARMS if measured else "ABCD"
    title = "Research taste ablation" if measured else "Open-ended idea generation and selection"
    scope = ("The selected protocol's held-out percentile measures how often it beats the other five "
             "options, giving half credit for ties." if measured else
             "These ideas were evaluated by reviewers alone. No experiments were run on the free-form ideas.")
    lines = [
        f"# {title}", "",
        f"{n} paired blocks across {len(stats['domains'])} domains. Each card received four blind ratings. "
        "The primary score averages importance, novelty, non-obviousness, information value and feasibility "
        f"equally on a 1–5 scale. {scope}", "",
        "| Arm | Generator | Selector | Blind mean |" + (" Percentile | Beat baseline |" if measured else ""),
        "| --- | --- | --- | ---: |" + (" ---: | ---: |" if measured else ""),
    ]
    for a in labels:
        arm = stats["arms"][a]
        gen = "Plain" if a in "AC" else "Spark"
        selector = "Plain" if a in "AB" else "Arena" if a in "CD" else "Arena + pilot"
        line = f"| {a} | {gen} | {selector} | {arm['blind']:.3f} |"
        if measured:
            line += f" {arm['percentile']:.1f} | {arm['wins_over_baseline']}/{n} |"
        lines.append(line)

    plain, spark = (stats["arms"][pool] for pool in POOLS)
    pool = (f"Across all proposals the blind means were {plain['blind']:.3f} for plain generation "
            f"and {spark['blind']:.3f} for Spark.")
    if measured:
        pool += f" Their held-out percentiles averaged {plain['percentile']:.1f} and {spark['percentile']:.1f}."
    lines.extend(["", pool, "", "## Blind scores by dimension", "",
                  "| Arm | Importance | Novelty | Non-obviousness | Information value | Feasibility |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for a in labels:
        vals = " | ".join(f"{stats['arms'][a]['dimensions'][dim]:.3f}" for dim in DIMENSIONS)
        lines.append(f"| {a} | {vals} |")

    lines.extend(["", "## Paired changes", "",
                  "| Contrast | Blind change | 95% interval | W/T/L | Sign-flip p |"
                  + (" Percentile change | 95% interval |" if measured else ""),
                  "| --- | ---: | ---: | ---: | ---: |" + (" ---: | ---: |" if measured else "")])
    for label, result in stats["contrasts"].items():
        blind = result["blind"]
        low, high = blind["ci95"]
        line = (f"| {label} | {blind['mean']:+.3f} | [{low:+.3f}, {high:+.3f}] | "
                f"{blind['wins']}/{blind['ties']}/{blind['losses']} | {blind['sign_flip_p']:.3f} |")
        if measured:
            pct_low, pct_high = result["percentile"]["ci95"]
            line += f" {result['percentile']['mean']:+.1f} | [{pct_low:+.1f}, {pct_high:+.1f}] |"
        lines.append(line)
    overlap, agreement = stats["overlap"], stats["agreement"]
    sensitivity = (f"Judges differed by {agreement['pairwise_review_mad']:.3f} points on average across "
                   f"pairs and cards. Arena changed the plain selector's choice in "
                   f"{n - overlap['A-C']['same_card']}/{n} plain pools and "
                   f"{n - overlap['B-D']['same_card']}/{n} Spark pools.")
    if measured:
        sensitivity += (f" The generators shared {agreement['mean_shared_protocols']:.2f} of three protocols "
                        f"on average. The pilot changed D in {n - overlap['D-E']['same_card']}/{n} blocks. "
                        "E uses extra pilot observations and is excluded from the factorial effects.")
    lines.extend([
        "", "Generation averages B−A and D−C. Selection averages C−A and D−B. "
        "Interaction is (D−C) − (B−A). Pool compares all three Spark proposals with all three plain proposals "
        "before selection.", "",
        "Wins, ties, losses and sign-flip p-values refer to paired changes in blind scores. "
        "The 95% intervals use a percentile bootstrap resampling whole domains, "
        "enumerating every ordered draw. Two-sided sign flips also operate on domains. The intervals and "
        "uncorrected p-values are descriptive. Few domains and related model families limit generalization. "
        "Blind scores measure model preferences. Independent scientific validation is still required.", "",
        sensitivity, "", "## Sensitivity to reviewer model", "",
        "| Reviewer | " + " | ".join(labels) + " |", "| --- |" + " ---: |" * len(labels),
    ])
    for model in stats["arms"]["A"]["by_model"]:
        vals = " | ".join(f"{stats['arms'][a]['by_model'][model]:.3f}" for a in labels)
        lines.append(f"| {model} | {vals} |")
    lines.extend(["", "## Held-out change from the domain baseline" if measured else "## Blind means by domain", ""])
    if measured:
        lines.extend(["Percentage points use different metrics across domains. Interpret rows separately. "
                      "Both datasets recur across domains, so even domain-level results may be correlated.", ""])
    lines.extend(["| Domain | Metric | " + " | ".join(labels) + " |", "| --- | --- |" + " ---: |" * len(labels)])
    for name, domain in stats["domains"].items():
        vals = " | ".join(f"{domain['arms'][a]['delta_pp']:+.3f}" if measured else
                          f"{domain['arms'][a]['blind']:.3f}" for a in labels)
        lines.append(f"| {name} | {domain['metric']} | {vals} |")
    return "\n".join(lines) + "\n"


render_open_summary = render_summary
