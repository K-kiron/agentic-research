# From research questions to evidence-linked answers

A **Study** owns research reasoning around one or more **Campaign** experiments.
It records eight reasoning steps through six structured agent roles, runs the planned
experiments locally, and produces a readable report. Campaign remains available on
its own for a task whose question and evaluation protocol are already defined.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/research-workflow-dark.svg">
  <img src="assets/research-workflow-light.svg" alt="Eight reasoning steps surround bounded campaign execution: question selection and importance, literature, gap, expected contributions and hypotheses, design, and evidence-linked synthesis." width="960">
</picture>

## Try the complete offline fixture

```console
agentic-research study-demo --directory ../study-demo
```

Choose a new directory. Open `../study-demo/study-report.html` and inspect
`../study-demo/conclusion.json`. The command uses scripted stage responses,
explicitly synthetic source notes, and real local campaign evaluator subprocesses.
It exercises the workflow without credentials or network calls. It is software
evidence, not a literature search, a novelty finding, or a research-quality benchmark.

## Prepare a dated brief and source corpus

Save a UTF-8 brief such as `/absolute/inputs/brief.json`:

```json
{
  "version": 1,
  "name": "robust-location-study",
  "topic": "Robust location estimation under positive contamination",
  "as_of": "2026-01-31",
  "sources": [
    {
      "id": "local_note",
      "title": "Operator-supplied local methods note",
      "url": "https://example.org/local-methods-note",
      "published": null,
      "accessed": "2026-01-30",
      "path": "sources/local-note.txt"
    }
  ],
  "budget": {"agent_calls": 6}
}
```

This is a shape example; the URL is a placeholder. Supply actual source text and
truthful provenance for your use. Input paths resolve relative to the brief file.
Creation snapshots the text and normalizes retained paths to `sources/ID.txt`.
IDs must start with a letter and contain only letters, digits, underscores, or
hyphens, with at most 64 characters. URLs require HTTP(S), a hostname, and no
credentials. `published` can be unknown; other dates use `YYYY-MM-DD`.
Source dates cannot exceed `as_of`, and publication cannot follow access.
An empty corpus is accepted at initialization but cannot support sufficient literature.

For the study commands, supply the corpus yourself or use the [retrieval CLI](retrieval.md).
The harness does not resolve citations or verify source identities or dates. Exact quote
validation proves that a quoted passage occurs in the supplied text. It does not
validate the interpretation or establish comprehensive, current coverage. Record
coverage limits even when the literature stage reports `sufficient`.

## Run the workflow

Provide an adapter implementing the [study and campaign roles](protocol.md#study-agent-interface).
Use an absolute adapter path because each process starts in a fresh temporary
directory. The command is a JSON argument array; quoting varies by shell.

```console
agentic-research study-init --brief /absolute/inputs/brief.json --study-dir /absolute/runs/study-01
agentic-research study-plan /absolute/runs/study-01 --agent-command '["python", "/absolute/study_adapter.py"]' --stages 2 --allow-execution
agentic-research study-status /absolute/runs/study-01
agentic-research study-report /absolute/runs/study-01
agentic-research study-plan /absolute/runs/study-01 --agent-command '["python", "/absolute/study_adapter.py"]' --allow-execution
agentic-research study-execute /absolute/runs/study-01 --agent-command '["python", "/absolute/study_adapter.py"]' --allow-execution
agentic-research study-synthesize /absolute/runs/study-01 --agent-command '["python", "/absolute/study_adapter.py"]' --allow-execution
agentic-research study-audit /absolute/runs/study-01
agentic-research study-report /absolute/runs/study-01
```

The first planning call accepts at most two stages so you can inspect questions and
literature. Omit `--stages` to continue through design. Planning dispatches the
adapter but does not execute designed experiment code. The execution command runs
trusted local child campaigns; synthesis is a separate research call after execution.
`--allow-execution` explicitly enables commands that dispatch local processes.
The adapter identity must remain stable for the study. No native provider integration
or model compatibility is implied by this command protocol.

## Inspect each reasoning step

| Step | Persisted role | Required reasoning and evidence |
| :--- | :--- | :--- |
| 1. Select research questions | `questions` | Candidate IDs, pursue/reject decisions, reasons, and the exact selected set. |
| 2. Explain importance and feasibility | `questions` | Why each question matters and whether it is tractable. A schema cannot establish practical value. |
| 3. Review literature | `literature` | Methods, findings, limits, source roles, exact quotes, recorded queries, and explicit coverage limits. |
| 4. Assess a research gap | `gap` | Selected RQ and source links, insufficiency, counterevidence, and proceed/revise/stop decision. |
| 5. Propose contributions | `proposal` | Expected contribution for each hypothesis; these remain proposals until assessed. |
| 6. State hypotheses and mechanisms | `proposal` | Matching RQ/gap references, mechanism, assumptions, alternatives, and falsification. |
| 7. Design experiments | `design` | All hypotheses covered, at least one comparison, controls, ablation rationale, uncertainty, confounders, rules, metrics, and analysis plan. |
| 8. Answer questions and assess contributions | `synthesis` | Exactly one answer per selected RQ and one assessment per hypothesis, with relevant finalized evidence, limitations, alternative explanations, and next questions. |

Between steps 7 and 8, each planned experiment uses a Campaign to evaluate its
baseline, search within its declared budget, freeze selection, and run the final
baseline/selected comparison. The study's six research-call budget is separate from
each child's campaign-call and evaluation budgets. These counters do not estimate
tokens or monetary charges.

Before execution, inspect the materialized task/evaluators and design, including the
success rule, failure rule, comparison, and analysis plan. Merely filling those fields
does not make an experiment adequate. The `ablation` field may explain why ablation
does not apply; it does not guarantee a separate ablation experiment was performed.

## Read answers alongside failures

Synthesis receives the accepted reasoning documents, a redacted design, and a sealed
execution registry. It must account for every hypothesis associated with a question
and every planned experiment testing those hypotheses. It cannot omit a failed test
to obtain a supported answer. A `supported` or `not_supported` answer requires complete
experiments with correct final results and citations to all their final baseline and
selected observations. An `inconclusive` answer can cite partial relevant evidence.

Contribution assessments use `supported`, `not_supported`, or `unresolved`. Supported
contributions require a supported RQ answer and the complete relevant final evidence.
All answers retain limitations and alternative explanations. Validators establish
reference consistency and evidence completeness; they do not decide whether the
scientific interpretation is right. A numeric improvement alone is not a novelty or
generalization claim.

| Artifact | What to inspect |
| :--- | :--- |
| `study-report.html` | Every stage in readable prose, source provenance, failures, RQ answers, contribution assessments, and evidence links. |
| `brief.json`, `sources/ID.txt` | The as-of boundary and retained source corpus. |
| `phases/STAGE/` | Requests, accepted or failed responses, and error records. |
| `experiments/ID/input/` | Materialized task, baseline, search evaluator, and final evaluator. |
| `experiments/ID/run/` | Child campaign state, candidate sources, observations, and report if generated. |
| `evidence.json` | Planned experiment outcomes and finalized observation IDs, paths, and hashes. |
| `conclusion.json` | Validated synthesis with RQ/hypothesis/experiment/evidence references. |
| `state.json` | Status, driver identity, reservations, usage, accepted-document/experiment references, and artifact hashes. |

Reports audit tracked evidence before writing. Prose is escaped and evidence links
are restricted to existing files under the study directory. A report can describe an
incomplete or rejected study; unaccepted stages and unavailable files remain explicit.

## Stop, failure, and revision

```console
agentic-research study-stop /absolute/runs/study-01
```

`STOP` is checked before research calls and each child agent/evaluator dispatch; it does not instantly
terminate a subprocess. Reservations are persisted before calls and failures remain
charged. Recovered unknown in-flight work becomes `interrupted` and is not silently
replayed. Malformed stage responses block acceptance and retain the response/error.
Insufficient literature and a `revise` gap require revision; no selected RQ and a
`stop` gap reject the study. These outcomes do not execute experiments.

A valid research response already in flight is retained before stopping. Remove
`STOP` explicitly to continue settled work without repeating that call. A stop after
final selection is sealed can leave a failed final evaluation; that campaign cannot
reopen search or repeat final measurements.

Budget exhaustion, interrupted work, failed children, and invalid final results must
remain visible. Synthesis cannot precede execution. Once complete, repeated synthesis
is a no-op and cannot rerun the held-out final workload. Changing the source corpus,
RQ, or design requires a new study; any earlier results are exploratory context.

This is a local harness for trusted cooperative programs. Driver commands and
evaluators have the host account's permissions. Redaction keeps final code and seeds
out of search payloads, but files remain on the same machine. Hash checks detect
changed tracked bytes while the manifest is intact; they do not provide secure
isolation, provenance attestation, or scientific validation.
