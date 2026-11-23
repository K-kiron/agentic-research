"""Final protocol: separate seeds and a prespecified range of outlier sizes."""

import argparse
import importlib.util
import json
import math
import random
from pathlib import Path


def evaluate(candidate, seed):
    spec = importlib.util.spec_from_file_location("candidate", candidate)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rng = random.Random(seed)
    errors = []
    for trial in range(30):
        location = rng.uniform(-3, 3)
        values = [location + rng.gauss(0, 1) for _ in range(90)]
        scale = (12, 25, 40)[trial % 3]
        values += [location + rng.uniform(scale, scale + 10) for _ in range(10)]
        rng.shuffle(values)
        estimate = module.estimate(values)
        if isinstance(estimate, bool) or not isinstance(estimate, (int, float)) or not math.isfinite(estimate):
            return {"correct": False, "score": -1e9, "rubrics": {"finite": False, "robust": False}, "metrics": {}}
        errors.append(abs(estimate - location))
    error = sum(errors) / len(errors)
    return {"correct": True, "score": -error, "rubrics": {"finite": True, "robust": error < 0.5},
            "metrics": {"mean_absolute_error": error, "trials": len(errors)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(evaluate(args.candidate, args.seed), allow_nan=False), encoding="utf-8")
