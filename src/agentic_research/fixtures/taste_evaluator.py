"""Standalone evaluator template. The design step appends one data split and a main call.

Data adapted from Art Kanke, rTaste (2026), https://github.com/ArtKanke/rTaste
under CC BY 4.0, https://creativecommons.org/licenses/by/4.0/.
The inputs are pre-execution features. Only the scorer uses outcome labels.
"""
import argparse
import csv
import io
import json
import math
import runpy
from collections import defaultdict
from pathlib import Path
from statistics import mean


def evaluate(policy, data, seed, objective):
    groups = defaultdict(list)
    for row in csv.DictReader(io.StringIO(data)):
        if int(row["paper"].replace(".", "")) == seed:
            groups[row["condition"]].append(row)
    if not groups:
        raise ValueError("Unknown paper ID for this split")
    results = defaultdict(list)
    tied = 0
    for group in groups.values():
        if sorted(int(r["slot"]) for r in group) != [1, 2, 3, 4, 5]:
            raise ValueError("Expected exactly five registered alternatives")
        scores = [
            policy["priority"](int(r["slot"]), int(r["rank"]), float(r["forecast"]), int(r["rank_sum"]))
            for r in group
        ]
        if not all(math.isfinite(s) for s in scores):
            raise ValueError("Invalid priority")
        # Uniform random choice among equal scores, evaluated in expectation.
        best = max(scores)
        picks = [r for r, score in zip(group, scores) if score == best]
        tied += len(picks) > 1
        for metric in ("good_bno", "good", "informative", "event", "auditors_first"):
            results[metric].append(mean(float(r[metric]) for r in picks))
        results["informative_miss"].append(
            mean(r["informative"] == "1" and r["event"] == "0" for r in picks)
        )
    metrics = {k: mean(values) for k, values in results.items()}
    metrics.update(policy_id=policy["POLICY_ID"], groups=len(groups), ties=tied)
    return {"score": metrics[objective], "metrics": metrics, "correct": True, "rubrics": {"one_pick": True}}


def main(data, objective):
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = evaluate(runpy.run_path(args.candidate), data, args.seed, objective)
    Path(args.output).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
