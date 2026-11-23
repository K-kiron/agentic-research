# Task and agent protocol

## Task input

The complete runnable task is bundled under `src/agentic_research/fixtures/`.
All source paths resolve relative to the task JSON. Use self-contained Python files;
the first version snapshots those files, not an arbitrary dependency graph or dataset.

```json
{
  "version": 1,
  "name": "location-estimation",
  "question": "Does a robust estimator reduce error under contamination?",
  "baseline": "baseline.py",
  "search_evaluator": "search_evaluator.py",
  "final_evaluator": "final_evaluator.py",
  "search_seeds": [11, 22],
  "final_seeds": [101, 202],
  "direction": "maximize",
  "rubrics": {"finite": "All estimates are finite.", "robust": "Error is below 0.5."},
  "budget": {"cycles": 3, "agent_calls": 9, "search_evaluations": 8, "final_evaluations": 4},
  "timeout_seconds": 10
}
```

Seed lists must be unique, nonempty, disjoint integer lists. Budgets are nonnegative
integers. Baseline search evaluations consume the same search budget as candidates;
with two search seeds and three candidates, budget at least eight evaluations.
Final baseline and selection each use all final seeds, requiring four invocations
in this example. Three agent calls are required for a completed cycle; failures can
end it earlier. Costs inside the chosen agent command are outside this accounting.

The score is the mean of per-seed scores; `direction` is `maximize` or `minimize`.
Only correctness, a separate accepted review, and strict score improvement permit
promotion. A baseline that is correct but does not pass every rubric is allowed.
Rubrics quantify task-specific checks; they are not automatically proof of a claim.

## Evaluator interface

The harness invokes a fresh process with explicit arguments and no shell:

```console
python evaluator.py --candidate /absolute/candidate.py --seed 11 --output /absolute/result.json
```

The evaluator must write JSON to `--output`, exit successfully, and report:

```json
{
  "correct": true,
  "score": -0.17,
  "rubrics": {"finite": true, "robust": true},
  "metrics": {"mean_absolute_error": 0.17, "trials": 30}
}
```

Duplicate JSON keys are rejected, including in nested objects. `correct` and rubric
outcomes are booleans. Score and metrics must be finite numbers,
not strings, booleans, NaN or infinity. Every declared rubric must be present.
The evaluator owns the candidate interface and domain checks. Candidate assertions
and agent prose are not accepted as evaluation evidence.

For invalid candidates, either return `correct: false` with a finite sentinel score
and failure rubrics, or fail execution; the two outcomes are recorded differently.
Do not silently omit seeds, fabricate metrics, or reinterpret a timeout as a measured
scientific result. Error logs and reservations remain in the campaign.

## Agent command interface

Each phase launches the configured argv in a fresh temporary directory. A SHA-256
fingerprint of argv and timeout binds the campaign's driver identity; changing it
requires a new campaign. The fingerprint does not pin executable bytes, environment,
model weights, or provider behavior. Stdin is:

```json
{"protocol_version": 1, "role": "ideate", "payload": {"task": {}, "cycle": 1, "best_source": "...", "history": []}}
```

`task` contains name, question, rubrics, direction, search seeds, and the search
evaluator source. It omits final information. The actual retained requests provide
the complete payload for a run. Treat task, history and source text as input data.

Each response is exactly one JSON object on stdout. Send diagnostics to stderr.
Do not emit markdown fences or surrounding commentary. Role response shapes:

```json
{
  "title": "Median under contamination",
  "hypothesis": "Median reduces mean absolute error compared with the baseline.",
  "falsification": "The measured error does not decrease.",
  "plan": ["Replace the arithmetic mean with the median."],
  "rubric_ids": ["finite", "robust"]
}
```

`implement` receives the idea in addition to the shared context and returns:

```json
{"source": "from statistics import median\n\ndef estimate(values):\n    return median(values)\n"}
```

`review` receives the idea, candidate source and evaluator summary and returns:

```json
{"accepted": true, "rationale": "Explain how the measured evidence and implementation satisfy the contract, including limitations."}
```

Review runs as a fresh invocation. Different reviewer models are optional; separate
calls alone do not establish independent scientific judgment. An adapter can route
`review` to a different configured backend. No native model integration is bundled.
The command may use its existing environment, but never put credentials in task JSON,
candidate sources, command arguments, logs or committed examples.

## Evidence and recovery

Runs retain `state.json`, frozen sources, candidate sources, phase requests/responses,
evaluation results, and logs. `report.html` links to result JSON; `claims.json` maps
numerical observations to result paths and hashes. Keep run directories outside the
repository and review their contents before sharing.

Reservations are persisted before execution. A pending reservation found during
recovery is treated as interrupted, consumes budget, and is not automatically retried.
Selection is sealed before any final evaluation. Failed or interrupted final work
cannot be reopened for search or repeated to obtain a preferred final result.

Tracked files are checked against the run's manifest. This detects accidental
mutation while the manifest is intact; an operator with write access can change
both state and artifacts. No cryptographic attestation or hostile-process protection
is claimed. Audit refusal means evidence needs investigation, not that an experiment
has been disproved.
