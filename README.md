<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" alt="Agentic Research — Run research loops. Keep the evidence." width="1200">
  </picture>
</p>

<p align="center">
  <strong>A local research workflow with explicit contracts and traceable evidence.</strong><br>
  Compare questions, test a hypothesis against a baseline, and trace each answer to its evidence.
</p>

<p align="center">
  <a href="#current-scope"><img src="https://img.shields.io/badge/status-experimental-DCC795?style=flat-square&amp;labelColor=263D34" alt="Status: experimental prototype"></a>
  <a href="#quickstart"><img src="https://img.shields.io/badge/Python-3.11%2B-8BCBB5?style=flat-square&amp;labelColor=263D34" alt="Python 3.11 or later"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/runtime_dependencies-0-8BCBB5?style=flat-square&amp;labelColor=263D34" alt="Zero runtime package dependencies"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8BCBB5?style=flat-square&amp;labelColor=263D34" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#visualization">Visualization</a> ·
  <a href="#the-research-loop">Research loop</a> ·
  <a href="#follow-the-evidence">Evidence</a> ·
  <a href="#bring-your-own-task">Custom tasks</a> ·
  <a href="#current-scope">Scope</a> ·
  <a href="#documentation">Docs</a>
</p>

---

Which experiment is worth running if you can afford only one? The **research**
command starts with a topic and dated sources. A panel compares three questions
and can decline them all. A **Study** checks the literature, states a falsifiable
hypothesis and designs a test. Each **Campaign** searches within a budget, freezes
its choice, then compares it with a baseline on separate final seeds.

> **Experimental.** Start offline to see a negative result. With your own model,
> planning stops before executing generated Python by default. Read the
> [pipeline guide](docs/pipeline.md) before enabling execution.

## Quickstart

**Python 3.11+ · No model credentials · No runtime package dependencies**

Run these commands from a source checkout. Choose a fresh directory for each run.

```console
python -m pip install -e .
agentic-research research --demo --directory ../taste-run
agentic-research study-audit ../taste-run
```

Open **`../taste-run/study-report.html`** to inspect the ballots and the final
comparison. The working draft **`../taste-run/manuscript.md`** links back to
the evidence. The offline demo uses scripted decisions and real local Python
evaluators to replay 415 archived rTaste experiments across seven papers.

The strongest development rule picks the proposal most likely to meet its
registered target. On three held-out papers, it finds a valuable, non-obvious
experiment **8.59%** of the time versus **11.36%** for uniform choice. Change
the objective to meeting the registered target and run again.

```console
agentic-research research --demo --objective event --directory ../taste-event
```

The same rule now scores **68.43% versus 45.40%**. These descriptive results use
a small public archive and model judgments. See the [rTaste benchmark](docs/taste-benchmark.md)
for the split, label definitions, data license and limitations.

[Plan your own study](docs/pipeline.md) using a local brief or an arXiv abstract
search and a chat model, Codex CLI or custom adapter. The original
`agentic-research study-demo --directory ../study-demo` remains available as a
smaller synthetic fixture.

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

## Visualization

### Live research workspace

On Windows, [open the desktop launcher](docs/workspace.md#desktop-launcher)
to configure providers, test a model, set the shared budget and start a team
from a research direction. After installation, double-click `xunzheng.exe`.
The launcher keeps API keys in memory and requires a separate decision to run code.

Choose [autonomous literature discovery](docs/workspace.md#autonomous-literature-discovery)
to start with a direction alone. Watch the team refine searches, read accessible
papers, follow references and identify missing evidence. Inspect each quotation
in its retained context before deciding which question deserves an experiment.

For [one project from a topic to a reviewed paper](docs/workspace.md#from-a-topic-to-a-reviewed-paper),
open the launcher or start a team with the following command. Use your
own model routes and spending limit. The PI starts the search in the workspace.

```bash
agentic-research workspace --topic "How does attention affect next-token predictions?" --discover --models ../routes.json --max-usd 10 --directory ../attention
```

Choose a paired experiment below to continue into writing. After archiving
the measurements, open **论文工作台** in the same project. Trace individual
claims to the original passages, inspect the reviews and approve a local
download. The experiment stays sealed during manuscript revisions.

For a paired study with scientific Python packages, public data or a local
language model, choose [**实证实验 · 数据与 GPU**](docs/workspace.md#configured-experiments).
The team proposes resources from a pinned catalog and explains its choice
of statistical test. The PI approves resource preparation and the actual
program separately. This optional route uses a non-root Ubuntu worker with
Bubblewrap. CPU execution targets Ubuntu 22.04 on x86-64. CUDA requires
a compatible NVIDIA GPU in WSL2.

To explore resources beyond the catalog, choose
[**Hugging Face · 自主检索**](docs/workspace.md#hugging-face-discovery).
The team searches public Hub metadata, selects a model and a dataset file,
and resolves compatible PyPI wheels. Check the pinned revisions, license
declarations and download size before approving installation. The same
isolated worker runs the program after separate PI approval.

For a self-contained simulation or algorithm comparison, choose
[**通用隔离实验 · Docker**](docs/workspace.md#isolated-python-experiments)
at question selection. Review the team's complete Python program, watch
development runs and repairs, then decide whether to iterate or lock one
held-out comparison. This optional route needs a local Linux Docker engine
and a trusted `python:3.11-slim` image.

For the first-letter probe question, use the optional
[GPT-2 intervention lab](docs/workspace.md#first-letter-intervention-lab).
Inspect the team's design and estimator code, approve development runs,
then lock one evaluation on separate words. Measurements run locally and
stream to the same project. This path ends with an evidence archive.

Start **Xunzheng (寻证号)** with a new offline research project and open the
loopback URL printed in the terminal.

```bash
agentic-research workspace --demo --directory ../live-study
```

For a [configurable research team](docs/teams.md), start a separate project.
Select a profile and research strategy for each member in **研究团队**.
The PI reviews original proposals, independent ratings and dissent before
committing to an experiment.

```bash
agentic-research workspace --demo --team --directory ../team-study
```

Review three questions, request a targeted reread, choose a direction and
approve its experiment separately. The pixel station follows committed events
through the Python evaluations and the working draft. Model calls and fees
are simulated in this demo. It needs no API key, archive or separate UI build.
See the [workspace guide](docs/workspace.md) for resuming, importing ranked
ideas, routing different model providers and sharing a project budget.

### First-trial archive

**Xunzheng (寻证号)** lets you follow a proposal from its first draft to the
jury vote. This Chinese-language viewer covers the [first paired taste trial](docs/taste-results.md)
across **18 tasks**, **108 proposals** and **324 locked Arena votes**.

[Watch Q18 · S3 in PR #7](https://github.com/K-kiron/agentic-research/pull/7).
The proposal asks whether semi-supervised training changes which examples a
model queries first. The anonymous rewrite kept the comparison but left out
**rank correlation** and **downstream label efficiency**, the two proposed measures.

https://github.com/user-attachments/assets/97d1449f-d1d6-4f1e-885c-3221deedd8ae

| LIVE · Follow the agents | REPLAY · Inspect a proposal |
| :--- | :--- |
| ![Four agent progress bars and the voting stage for Q18 S3 at event 600](docs/assets/xunzheng-live.png) | ![Q18 S3 diagram with dashed outlines around the two measures missing from the anonymous version](docs/assets/xunzheng-q18-s3.png) |
| Watch the writer, editor, reviewer and analyst advance through **1,916 events** on a simulated clock. | Trace revisions and votes, then open **图解** to compare the original and anonymous versions of any proposal. |

[Build the viewer locally](tools/xunzheng/README.md) using the private evidence ZIP
or the original first-trial viewer. These inputs are separate from the
Quickstart demo and are excluded from the repository. Playback requires no
model credentials and starts no experiments.

## Compare research ideas

Use [ideate](docs/ideate.md) to turn a topic and a small literature collection
into three testable proposals. A ResearchStudio-Idea adaptation drafts and
challenges them. The pinned Paper Idea Arena jury compares each proposal to
four published peers, then exports the selected proposal as a Study brief.

Use [taste-ablation](docs/taste-ablation.md) to separate generation, selection
and pilot effects. The first [paired trial](docs/taste-results.md) found little
difference in overall blind scores. Both commands are opt-in. Paid runs need
OpenAI access and a cumulative limit. The benchmark also needs the optional
`taste` dependencies for local classifier experiments.

## The research loop

A study tracks six stages. The `research` command expands the first stage into
a proposal and three ballots. Each card must identify the decision at stake, the
remaining gap, an alternative explanation, a discriminating test and what would
change after a negative result. Experiments run between design and synthesis.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/research-workflow-dark.svg">
    <img src="docs/assets/research-workflow-light.svg" alt="A supplied topic and dated source corpus feed question selection, importance, literature, gap, expected contributions, hypotheses, design, bounded campaign experiments, and evidence-linked synthesis. Rejected or insufficient plans stop before execution." width="960">
  </picture>
</p>

Use a dated local corpus, retrieve arXiv abstracts or let a desktop team
build an evidence set from accessible article text. Exact quote checks
bind responses to saved text. Coverage, interpretation and novelty still need
review. [Inspect the selection rules and stopping conditions →](docs/pipeline.md)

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

For the lower-level `study-*` commands, supply a dated brief and local UTF-8 source
corpus, then connect an adapter for six research roles and three experiment roles. The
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
| Serial study stages, bounded campaigns and concurrent taste ballots | Parallel campaign workers and multi-file candidate editing |
| Question, gap, hypothesis, design, and synthesis contracts | Automatic proof of novelty, feasibility, or scientific validity |
| Local sources, arXiv discovery, body text and exact quote checks | Comprehensive literature coverage or independent citation verification |
| Paired tests, pinned packages, two public datasets and optional local CUDA in Xunzheng | Arbitrary package and dataset URLs or GPU cluster scheduling |
| Call and evaluation limits, timeouts, optional project ledger with model reservations | A provider-side cost guarantee or a cap on unmetered external tools |
| Hash checks, sealed evaluation and offline Docker or Bubblewrap runs in Xunzheng | Hostile-code protection or isolation for all workflows |
| HTML reports and an evidence-linked Markdown draft | Submission-ready papers or research-quality guarantees |
| [Xunzheng](#visualization) live project events and first-trial replay | Remote Docker workers or live shell access |

**Run trusted, cooperative code only.** The Docker and Bubblewrap options
isolate experiment programs. A CUDA program can access the local GPU.
External agent commands and conventional campaign evaluators run with the
host account's permissions. Project files remain on the same machine.

Disjoint seeds do not prove disjoint datasets. Hashes detect changes while the local
manifest remains intact; they cannot validate the science. External agents may incur
costs, and real model/provider trials are not part of the software checks.

## Documentation

| Guide | Start here when you want to… |
| :--- | :--- |
| [Research pipeline](docs/pipeline.md) | Compare questions, inspect a plan, then resume the experiment. |
| [Model driver](docs/model-driver.md) | Connect a chat endpoint and configure credentials. |
| [Retrieval](docs/retrieval.md) | Search arXiv abstracts or curate a snapshot before model use. |
| [rTaste benchmark](docs/taste-benchmark.md) | Reproduce the archived proposal-selection comparison. |
| [Idea generation](docs/ideate.md) | Run IdeaSpark-style generation and a blind Arena jury on a topic. |
| [Taste ablation](docs/taste-ablation.md) | Compare generators and selectors on the same tasks. |
| [Research viewer](tools/xunzheng/README.md) | Build Xunzheng, replay proposals and simulate local event delivery. |
| [Tool handoffs](docs/handoffs.md) | Import an IdeaSpark proposal, prepare an Arena deck or launch P-Accept. |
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
See [pipeline influences and optional integrations](docs/pipeline.md#optional-tools).
The code uses the [MIT License](LICENSE). The [derived rTaste data](docs/taste-benchmark.md#attribution-and-reproduction)
uses CC BY 4.0.
