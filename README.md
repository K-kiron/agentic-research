# Agentic Research

A local experimental research loop: formulate a hypothesis, implement a candidate,
measure it against a fixed evaluator, review the evidence, and retain the result.

Agentic Research combines the persistent control ideas in
[DutyLoop](https://github.com/K-kiron/dutyloop) with the contract and evidence workflow
in [The Agentic Scientist](https://arxiv.org/abs/2610.18933). It is an independent,
small Python implementation, not a fork or a reproduction of that system.

**Status: experimental prototype.** The bundled demonstration uses scripted agent
decisions and real local evaluator processes. No model credentials are needed.
The command adapter is a documented integration protocol; compatibility with any
particular model or coding-agent CLI has not been validated.

## Try the offline example

Requires Python 3.11 or newer. From this checkout:

```console
python -m pip install -e .
agentic-research demo --directory ../research-demo
```

The destination must be new. Open `../research-demo/run/report.html` to inspect the
run, candidates, per-seed metrics, failed attempts, hashes, and budget accounting.
The installed wheel also includes the demonstration files.

The task compares an arithmetic mean with a median on synthetic samples containing
positive outliers. Three scripted cycles exercise an invalid candidate, an improved
candidate, and a negative comparison. This checks orchestration behavior; it does
not demonstrate autonomous scientific discovery or novelty.

## What it does

- Snapshots a research question, baseline, two evaluator programs, seed lists, rubrics,
  score direction, and execution limits.
- Separates `ideate`, `implement`, and `review` into recorded agent invocations.
- Runs evaluator-owned correctness, score, and rubric checks for every search seed.
- Records contract completion separately from candidate promotion. Promotion requires
  a correct result, review acceptance, and a strictly better search score.
- Persists reservations before work and retains errors and interrupted attempts.
- Seals selection before final evaluation; final results cannot feed another search
  cycle in that campaign.
- Audits hashes of tracked sources and evidence before reporting, with direct
  observation-to-result links in HTML and JSON.

```text
Task + baseline -> hypothesis -> implementation -> search evaluation -> review
                         ^                                     |
                         +------ retained evidence / budget ---+
                                      |
                                freeze selection
                                      |
                      final baseline + selected evaluation
                                      |
                              evidence report
```

## Run your own task

Prepare the task JSON and Python sources described in [the protocol guide](docs/protocol.md).
Candidates expose the interface required by your evaluator; the harness itself does
not assume a particular scientific domain.

```console
agentic-research init --task /absolute/task/task.json --run-dir /absolute/runs/study-01
agentic-research run /absolute/runs/study-01 --cycles 1 --allow-execution --agent-command '["python", "/absolute/my_agent_adapter.py"]'
agentic-research status /absolute/runs/study-01
agentic-research finalize /absolute/runs/study-01 --allow-execution
agentic-research audit /absolute/runs/study-01
agentic-research report /absolute/runs/study-01
```

Use absolute script paths because each driver invocation has a fresh temporary working
directory. JSON argument quoting depends on the shell. The adapter receives one JSON
request on stdin and returns one JSON object on stdout. It can route roles to separate
models or tools; it must adapt their actual interfaces to this protocol.

Call `run` again to continue a healthy campaign within its original budget. A failed
or uncertain reservation remains charged. Finalization permanently ends search,
including when final evaluation fails. It is not a preview or an automatic repair
loop. Start a separately documented study when the scientific protocol changes.

`agentic-research stop RUN_DIR` writes a `STOP` sentinel, observed between bounded
operations. It does not instantly interrupt a subprocess. Remove that file explicitly
when intending to continue a stopped search.

## Scope and limits

This version supports **one Python candidate file**, serial cycles, self-contained
Python evaluators, and trusted cooperative local processes. It has no container
sandbox, network isolation, dataset access control, GPU scheduling, parallel workers,
literature retrieval, automated ablation design, or manuscript generation. Imported
external packages/data are not snapshotted; use self-contained fixtures for complete
provenance in this version.

Final evaluator contents, final seeds, and final results are omitted from agent
payloads. They remain files on the same host: this is a workflow boundary, not a
defense against a malicious agent. Disjoint seed lists do not prove disjoint datasets.
An evaluator can also be wrong; schema validation and hashing cannot establish the
scientific validity of a metric, rubric, or hypothesis.

Limits count agent calls, per-seed evaluations, and per-process time. They are not
token or dollar limits. External commands inherit the operator's environment and
may incur costs. No real model/provider trial is included in the software checks.

## Development and design

```console
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check src tests
python -m compileall -q src
python -m build
```

[Architecture](docs/architecture.md) · [Task and agent protocol](docs/protocol.md) ·
[Research basis](docs/research-basis.md) · [Contributing](CONTRIBUTING.md)

MIT licensed. No upstream implementation code is vendored.
