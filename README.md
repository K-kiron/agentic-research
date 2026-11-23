<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" alt="Agentic Research — Run research loops. Keep the evidence." width="1200">
  </picture>
</p>

<p align="center">
  <strong>A local research workflow with explicit contracts and traceable evidence.</strong><br>
  Select questions, review a supplied corpus, design experiments, and inspect evidence-linked answers.
</p>

<p align="center">
  <a href="#current-scope"><img src="https://img.shields.io/badge/status-experimental-DCC795?style=flat-square&amp;labelColor=263D34" alt="Status: experimental prototype"></a>
  <a href="#quickstart"><img src="https://img.shields.io/badge/Python-3.11%2B-8BCBB5?style=flat-square&amp;labelColor=263D34" alt="Python 3.11 or later"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/runtime_dependencies-0-8BCBB5?style=flat-square&amp;labelColor=263D34" alt="Zero runtime package dependencies"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8BCBB5?style=flat-square&amp;labelColor=263D34" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#the-research-loop">Research loop</a> ·
  <a href="#follow-the-evidence">Evidence</a> ·
  <a href="#bring-your-own-task">Custom tasks</a> ·
  <a href="#current-scope">Scope</a> ·
  <a href="#documentation">Docs</a>
</p>

---

Agentic Research connects a **Study** research workflow to bounded **Campaign** experiments.
A study records question selection, source-grounded literature review, gaps, expected
contributions, hypotheses, experiment design, execution, and synthesis. Each experiment
uses the existing campaign loop with its own baseline, evaluation protocol, and budget.

> **Prototype, with a working offline example.** The demo uses scripted agent decisions
> and real evaluator processes. The study demo also uses explicitly synthetic source
> notes. These fixtures demonstrate orchestration; live model integrations, literature
> retrieval, novelty, and autonomous research quality have not been validated.

## Quickstart

**Python 3.11+ · No model credentials · No runtime package dependencies**

From a source checkout:

```console
python -m pip install -e .
agentic-research study-demo --directory ../study-demo
```

Open **`../study-demo/study-report.html`** for the complete research narrative, question
answers, contribution assessments, limitations, and links to final observations.
`conclusion.json` retains the validated synthesis. Choose a new destination directory
for each demo and keep generated runs outside the repository.

To inspect the original experiment loop on its own:

```console
agentic-research demo --directory ../research-demo
```

Open **`../research-demo/run/report.html`** to inspect the experiment. Choose a new
destination directory for each demo; keep generated runs outside the repository.

The example compares a mean and a median on synthetic samples with positive outliers.
Three fixed cycles make the controls visible:

| Cycle | Candidate | What the demo exercises |
| :--- | :--- | :--- |
| 01 | Nonfinite estimate | Retain an invalid result without promotion. |
| 02 | Median estimator | Evaluate and select an improved candidate. |
| 03 | Arithmetic-mean control | Retain a correct result that does not improve the selected score. |

The selected candidate and baseline then run on separate final seeds. This is a small
numerical fixture, not a claim of scientific discovery.

## The research loop

The outer study asks whether a question is worth pursuing before creating experiments.
It uses six structured research calls; the eight reasoning steps separate question
importance from selection and expected contributions from hypotheses. Experiments
execute between design and synthesis.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/research-workflow-dark.svg">
    <img src="docs/assets/research-workflow-light.svg" alt="A supplied topic and dated source corpus feed question selection, importance, literature, gap, expected contributions, hypotheses, design, bounded campaign experiments, and evidence-linked synthesis. Rejected or insufficient plans stop before execution." width="960">
  </picture>
</p>

The corpus comes from an operator or external adapter. Exact quote checks bind
literature responses to supplied text; they do not perform live retrieval or verify a
complete, current bibliography. Gap and synthesis validators check structure and
traceability, while scientific judgment remains open to review.
[Run your own study →](docs/research-workflow.md)

Within each experiment, the campaign keeps its original search and finalization boundary:

A task contract fixes the question, candidate interface, evaluators, seed lists, rubrics,
and limits. Search can continue within that budget. Final evaluation begins only after
selection is frozen.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-dark.svg">
    <img src="docs/assets/workflow-light.svg" alt="Task and baseline feed a bounded hypothesis, implementation, evaluation and review loop. Freezing selection ends search; final evaluation compares baseline and selection before reporting." width="760">
  </picture>
</p>

**The final stage is a one-way boundary.** Final results cannot feed another search
cycle in the same campaign, including after a failed final evaluation.

Three outcomes stay separate:

| Outcome | What it means |
| :--- | :--- |
| **Correct result** | The evaluator accepted the candidate on the declared workload. |
| **Contract complete** | The result is correct, the review accepts it, and the idea's target rubrics pass. |
| **Candidate promoted** | The result is correct, the review accepts it, and its search score strictly improves. |

Passing a rubric, improving a score, and supporting a scientific conclusion are different
judgments. A fresh review invocation makes the decision inspectable; it does not establish
independent scientific validation.

## Follow the evidence

Every campaign retains its hypotheses, candidate sources, review decisions, per-seed
results, and failures. The report links numerical observations to result files instead
of treating agent prose as experimental evidence.

The study adds accepted stage requests/responses, source snapshots, an execution
registry, and a readable `study-report.html`. Answers must account for every planned
test of their hypotheses, including failed or conflicting experiments. Supported or
not-supported answers require completed, correct final tests and references to all
their final observations. These rules enforce an evidence trail, not the truth of the
answer. Audit failure blocks reporting.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/evidence-dark.svg">
    <img src="docs/assets/evidence-light.svg" alt="Task and code, measured results, and ideas and reviews are recorded in a SHA-256 artifact manifest. Audited files support the report and observation-to-evidence map." width="760">
  </picture>
</p>

| Open this artifact | To inspect |
| :--- | :--- |
| `report.html` | Search history, final correctness, scores, budgets, and evidence links. |
| `claims.json` | Numerical observations mapped to result paths and hashes. |
| `state.json` | Campaign state, reservations, candidate selection, and the artifact manifest. |
| Retained source and result files | The code, per-seed measurements, captured logs, and error records. |

Reservations are saved **before execution**. Failed and uncertain attempts remain charged.
Changed tracked artifacts block acceptance or reporting; interrupted work is not silently
replayed. [Read the persistence contract →](docs/architecture.md#persistence-interruption-and-final-selection)

## Bring your own task

For an outer study, supply a dated brief and local UTF-8 source corpus, then connect an
adapter for the six research roles and the three experiment roles. The
[study workflow guide](docs/research-workflow.md) includes executable commands and the
[protocol guide](docs/protocol.md#study-agent-interface) describes the additional roles.

Supply a task JSON, a baseline Python file, and search/final evaluator programs. Connect
an agent command through the [JSON protocol](docs/protocol.md): one request on stdin,
one response on stdout, with separate `ideate`, `implement`, and `review` roles.

The adapter defines an integration contract, not native compatibility with a specific
model or coding tool. An adapter may route the review role to a different backend.

<details>
<summary><strong>Initialize, run, inspect, and finalize a campaign</strong></summary>

Replace the paths below with your own. The `run` and `finalize` commands execute trusted
local code and require `--allow-execution`.

```console
agentic-research init --task /absolute/task/task.json --run-dir /absolute/runs/study-01
agentic-research run /absolute/runs/study-01 --cycles 1 --allow-execution --agent-command '["python", "/absolute/my_agent_adapter.py"]'
agentic-research status /absolute/runs/study-01
agentic-research finalize /absolute/runs/study-01 --allow-execution
agentic-research audit /absolute/runs/study-01
agentic-research report /absolute/runs/study-01
```

Use absolute adapter paths: every invocation starts in a fresh temporary working
directory. JSON argument quoting varies by shell.

Call `run` again to continue a healthy campaign within its original budget.
**`finalize` permanently ends search**, even when final evaluation fails.

To request a stop:

```console
agentic-research stop /absolute/runs/study-01
```

The `STOP` file is observed between bounded operations; it does not instantly interrupt
a subprocess. Remove it explicitly when intending to continue a stopped search.

</details>

## Current scope

| Available in this prototype | Outside the current scope |
| :--- | :--- |
| Serial study stages and bounded campaign experiments | Parallel workers and multi-file candidate editing |
| Question, gap, hypothesis, design, and synthesis contracts | Automatic proof of novelty, feasibility, or scientific validity |
| Local source snapshots, exact quote checks, and coverage limits | Live literature retrieval or verified complete/current bibliographies |
| Self-contained Python evaluators and explicit seed lists | External dataset/dependency snapshots and GPU scheduling |
| Persisted call/evaluation budgets and per-process timeouts | Token or dollar limits inside an external agent |
| Hash checks and a sealed final-selection phase | Container isolation, network restrictions, or hostile-code protection |
| HTML study/campaign reports and observation-to-evidence links | Manuscript generation or research-quality guarantees |

**Run trusted, cooperative code only.** Agent commands and evaluators run with the host
account's permissions. Final fields are omitted from agent requests, but the files remain
on the same machine.

Disjoint seeds do not prove disjoint datasets. Hashes detect changes while the local
manifest remains intact; they cannot validate the science. External agents may incur
costs, and real model/provider trials are not part of the software checks.

## Documentation

| Guide | Start here when you want to… |
| :--- | :--- |
| [Research workflow](docs/research-workflow.md) | Run a study from question selection to evidence-linked answers. |
| [Architecture](docs/architecture.md) | Understand the state machine, recovery behavior, and trust boundary. |
| [Task and agent protocol](docs/protocol.md) | Write an evaluator or connect an agent. |
| [Research basis](docs/research-basis.md) | Trace the design to the paper and inspected upstream code. |
| [Robust location example](examples/robust-location/README.md) | Understand the bundled offline experiment. |
| [Contributing](CONTRIBUTING.md) | Develop and verify changes. |

<details>
<summary><strong>Local development commands</strong></summary>

```console
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check src tests
python -m compileall -q src
python -m build
```

The [CI workflow](.github/workflows/ci.yml) exercises Windows, Linux, and macOS on
Python 3.11 and 3.13. Check [actual run results](https://github.com/K-kiron/agentic-research/actions)
for the commit you use.

</details>

---

Inspired by [DutyLoop](https://github.com/K-kiron/dutyloop) and
[The Agentic Scientist](https://arxiv.org/abs/2610.18933), with its
[official open-source implementation](https://github.com/SakanaAI/AI-Scientist-v3).
This is an independent implementation; no upstream code is vendored.

[MIT License](LICENSE)
