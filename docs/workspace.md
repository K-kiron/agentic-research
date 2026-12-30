# Live research with Xunzheng

Run the local web interface from an installed package, or from a checkout
installed with `python -m pip install -e .`. Keep project directories outside
the repository. Use a new directory for each project.

## Try the offline project

For independent readers, proposal authors and a configurable judging panel,
see the [research team guide](teams.md). Omit `--team` for the original
single-proposer demonstration below.

```bash
agentic-research workspace --demo --directory ../live-study
```

Open the printed URL in a modern browser. The service listens only on
127.0.0.1. Anyone with the full URL on this machine can read project material
and make PI decisions. Keep it private. A restart creates a new URL.

1. Open **PI 收件箱**. Compare the three questions and inspect the reviewers'
   objections. The scripted reviewers disagree. Request **补读材料** for a
   second look at the same source. The original votes remain visible.
2. Choose RQ1 (value and novelty), RQ2 (registered target achieved) or RQ3
   (informative outcome). **确认选题** authorizes planning. In this fixed demo,
   an alternative question is saved as a note. A model project can revise the
   question and ask three judges for a fresh, blinded round.
3. Review the comparison, metric and success rule. **批准并执行** starts the
   experiment after confirmation. The demo runs the bundled rTaste evaluator
   on four search papers and three held-out papers. It uses scripted roles,
   simulated fees and archived observations. It does not generate evidence
   about a new research direction.
4. Watch cycles and scores, then open the report, draft or ledger. Search
   scores are exploratory. Final scores are shown only after selection and
   capture of the evaluation records. The draft needs scientific review.

**暂停显示** freezes this tab. **暂停研究** asks the worker to wait at the
next safe point. Requests and evaluator processes already running may finish.
Closing a tab leaves the worker running. The latest snapshot includes recent
events. The server also supports replay by committed event ID. Duplicate PI
commands have one receipt and a decision from an old tab cannot replace a
newer one. The separate [first-trial archive](../tools/xunzheng/README.md)
retains its own simulated playback clock.

Use Ctrl+C in the server terminal when idle at a PI decision or after
completion. Reopen the same project with the following command.

```bash
agentic-research workspace --resume --directory ../live-study
agentic-research study-audit ../live-study/study
```

The project contains `project.sqlite3` (events, state and commands),
`budget.sqlite3` (reservations and settlements) and `study/` (sources, review
rounds, plans, programs, results and reports). Preserve them together. Inspect
the full `study/study-report.html` locally to access raw evidence. The web
view deliberately exposes a smaller set of links.

## Desktop launcher

Install once with Python 3.11 or later, Tk and a browser. For native providers and PDF support
use `python -m pip install -e ".[models]"` in a virtual environment. On Windows
double-click `Scripts/xunzheng.exe` in that environment. The installed command
is `xunzheng`. Leave the small desktop window open while working. Use its
button to reopen the setup page. Keep the private local links to yourself.

1. **模型与预算**. Add profiles with unique aliases, model IDs, output limits
   and input/output prices in USD per million tokens. Choose OpenAI,
   Anthropic, Google or a trusted compatible Chat Completions endpoint.
   For compatible providers enter a base URL including the API version,
   without the final `/chat/completions` path. Remote endpoints require HTTPS.
   Only loopback compatible models can run without a key. Prices are manual.
   Check the provider's rates and quotas before spending.
2. **测试连接** sends a short JSON request with up to 128 output tokens to
   the selected model. It may cost money. The test checks for a JSON success
   response. It does not establish research task quality or compatibility
   with longer outputs. Review the elapsed time, reported tokens and estimated
   charge. A failed response with usage still costs money. Unknown usage
   freezes the draft. Verify the provider receipt before spending again.
   **另建项目** leaves the old ledger on disk. Refreshing a page or editing
   a draft's limits never refunds a test.
3. **研究方向**. Enter a topic and leave **自主调研** selected for
   [autonomous discovery](#autonomous-literature-discovery) after launch.
   Alternatively choose **检索 arXiv 摘要** for a single snapshot of 1–20
   abstracts at project creation, with an optional search query, or
   **粘贴资料** for one source with a title, HTTP(S) citation
   URL and text. The application does not visit that citation URL. Only
   supply material you may share with the selected providers.
4. **配置研究团队** creates the project, freezes model routes and prices and
   opens the [member editor](teams.md). Choose each member's profile, lens,
   strategy and limit. **保存团队** saves without calling any models.
   **启动研究** starts paid dispatch after confirmation. The project budget
   includes the probes and a reserve for synthesis. Individual and group
   ceilings use the same funds.
5. Open the **PI 收件箱** to select, revise or reject proposals. When selecting
   a question, choose **实验方式**. The [configured](#configured-experiments),
   [Hugging Face](#hugging-face-discovery),
   [Docker](#isolated-python-experiments) and [first-letter](#first-letter-intervention-lab)
   labs have separate approval steps. Leave host execution disabled for these labs.
6. For **常规研究流程** only, expand the experiment files at design review
   and inspect the actual Python. To enable a trusted design in an
   isolated environment, return to **本地项目**,
   select this project, check the local execution permission and reopen.
   The PI must still approve the experiment separately. This runs generated
   programs, including later candidates, under your account. There is no
   built-in sandbox. Leave execution disabled if this is unsuitable.

Desktop projects live under `Xunzheng` in the current user's home directory.
The desktop window owns the local service. Exit at a team, selection or design
decision or after completion. Resolve pending budget requests first.
**本地项目** reopens a study or copies its public model settings into a new one.
Model IDs, endpoints, aliases, prices and research records persist locally.
Use the password fields exclusively for keys. The launcher never saves these
fields to the project. Reenter keys to resume unfinished work after exiting.
Completed results can be viewed without keys. A stale setup page cannot
repeat a probe. If a response is lost, refresh and inspect project history
and the budget before trying again.

For a development check with no hosted provider, run
`python tools/xunzheng/fixture_provider.py` from the installed checkout.
Use the printed loopback URL, a blank key and compatible profiles named
`fixture-research`, `fixture-reader` and `fixture-review` as the model IDs.
`fixture-fail` exercises a failed check with a synthetic usage receipt.
For the full replay, paste the [rTaste corpus](taste-benchmark.md) note
“The released data contains 83 groups of five registered experiments on seven seed papers.”
and cite the [archive](https://github.com/ArtKanke/rTaste/tree/641f2c6d23ce50da59f57e1bb36220cc98d38146/data).
Select one of the original questions. The local fixture scripts model responses
and billing. The Python evaluations use the bundled observations.

## From a topic to a reviewed paper

Use the desktop launcher's **自主调研** option or start the same type of team
from the CLI. Prepare [model routes](#model-routes) first. The example uses a
project cap of ten USD and reserves two within that cap for closing work.
Use prices and limits appropriate to your providers.

```bash
agentic-research workspace --topic "How does attention affect next-token predictions?" --discover --agent-calls 12 --models ../routes.json --max-usd 10 --holdback-usd 2 --directory ../attention
```

1. Check the roster and budget in **研究团队**. The project starts with no
   papers. **启动研究** permits model calls and public literature searches.
   `--discover` uses the default team unless you pass `--team ROSTER.json`.
   The CLI experiment allowance defaults to 12 calls, with a range of 6–16.
   Omit `--arxiv-query` and `--limit` here. Those options select a fixed
   snapshot in a separate workflow.
2. Inspect **文献追踪**, proposals and independent ballots. In **PI 收件箱**,
   choose the question and a paired experiment. Use **实证实验** for the
   pinned catalog, **Hugging Face** for public discovery or **通用隔离实验**
   for an offline Python comparison. See the worker requirements below.
   Leave host execution off. The conventional Study produces a working
   draft and the first-letter lab ends with its own archive.
3. Review any proposed resources and approve them separately. Inspect the
   program, comparison, sampling unit, primary test, sensitivity check and
   decision rule before the pilot. After development review, lock the tested
   version only if the comparison is valid. The held-out run is single use.
   Check the analysis and archive it. An inconclusive finding is reportable.
4. Open **论文工作台** from the same workspace. Set a claim allowance and
   start writing from the archive or explicitly authorize a literature search.
   Inspect the initial report, answers to the three reviewers and the
   revised paper. Address any remaining evidence gaps before authorizing
   local export. Download **整包 ZIP** and keep the project directory as well.

To return to a CLI project, stop at a decision or after export. Reopen it
with the original model configuration and check the study independently.

```bash
agentic-research workspace --resume --directory ../attention --models ../routes.json
agentic-research study-audit ../attention/study
```

The study audit checks the experiment archive. The paper desk checks the
manuscript against the retained study and approval before serving the
download. Reopening an archived experiment does not run the worker. Inspect
the local project and ZIP together when reviewing the evidence.

## Autonomous literature discovery

For example, enter `LLM mechanistic interpretability`, configure the team and
confirm **启动研究**. Project creation in this mode saves the direction locally.
Retrieval starts after launch confirmation. The model router, reader strategies,
individual and group limits and project ledger apply to planning, selection,
each reading segment and gap assessment. A batch can use up to 33 discovery
calls before independent cross-checks, proposals and votes. Full texts can
need substantial context and budget.

Open **文献追踪** during research or from PI review. The three views update
as the worker commits events.

- **检索路线** shows objectives, queries, results, paper selection, missing
  controls and possible questions. Each planner receives prior searches, gaps
  and grounded notes to guide a search for alternatives and counterevidence.
- **论文与引用** shows metadata, progress and links between papers. The reader
  can pick up to two papers per round. From round two onwards, a batch lookup
  checks up to eight identifiable arXiv references from the previous readings.
  The reader selects among these and unexamined search results. This follows
  outgoing references only. A listed or resolved title may never be read.
- **证据与问题** separates exact passages from interpretation and limitations.
  Use **定位原文** to inspect the local extraction. The server checks the
  retained bytes against the study manifest before returning text.

Each round runs up to two short model-written searches with up to six results
each. Keywords go to arXiv and can also go to Hugging Face Papers if arXiv
fails or finds nothing. Article requests use validated arXiv IDs. Models
receive the direction, paper data, extracted text and any PI feedback. Avoid
private information. Check rights and provider policies before sharing text.

The reader tries arXiv HTML first, then PDF with the optional `pypdf` package.
Limits are 8 MB for HTML, 16 MB and 80 pages for PDF, 100,000 extracted body
characters per paper and 25,000 characters per reading segment. A completed
read means the reader processed every segment of the available extraction
without a detected truncation. Extraction normalizes whitespace and can miss
figures, equations, columns or appendices. There is no image OCR. Failed
retrieval leaves metadata only. Partial reads are labeled and can supply
individual passages. Inspect the original publication before relying on them.

The team needs two productive search rounds, evidence from two or more
papers including a complete read, and a positive assessment with a testable
question. After three rounds without enough support, or an invalid discovery
answer, the PI can stop or approve a fresh, separately metered batch. Include
a narrower focus in the PI note. Earlier queries and gaps inform the next
plan. Prior costs remain on the ledger. A proposed question still needs human
judgment about novelty and value.

The original topic stays in `study/brief.json`. Search responses, extractions
and model exchanges are retained under `study/review/discovery/`. The effective
brief there points to selected verbatim passages in `study/sources/`. The
interpretations are kept separately in `context.json`. Cross-checks and authors
receive the notes and exact passages. Only the first author sees the planner's
lead question. Other authors rotate through primary papers to explore alternative
tests. Similar proposals remain possible. A PI reread after review uses
the frozen corpus. Resume reuses recorded results and refuses to repeat
uncertain model requests. Keep all project material private.

## Configured experiments

Choose **实证实验 · 数据与 GPU** in a model-backed team project for paired
comparisons with third-party libraries, a dataset or a local model. The
research team selects resources by catalog ID. A project can use CPU alone.
The scripted offline demo uses a different workflow.

### Prepare the worker

Keep the [desktop launcher](#desktop-launcher) on Python 3.11 or later.
The separate experiment worker targets **Ubuntu 22.04 x86-64** with
`/usr/bin/python3` at 3.10, system pip, `dpkg-deb` and `libseccomp.so.2`.
Run it as a regular user with unprivileged user namespaces and a working
systemd user manager. The worker checks cgroup v2 limits for memory, swap
and tasks. It needs a writable private cache and local storage that supports
hard links. It does not change system packages or permissions.

Use native Ubuntu for CPU or an existing WSL2 distribution named exactly
`Ubuntu` on Windows. Keep the application and project on local drives
accessible under `/mnt/<drive>`. In PowerShell, check the distribution name
and WSL version with `wsl.exe --list --verbose`, then enter `wsl.exe -d Ubuntu`.
In the target Linux shell, check the user, interpreter and session.

```bash
id -u
/usr/bin/python3 --version
/usr/bin/python3 -m pip --version
systemd-run --user --scope --quiet /usr/bin/true
```

The UID must be nonzero. CUDA support targets one NVIDIA GPU in WSL2
with a compatible driver, `/dev/dxg` and the driver libraries under
`/usr/lib/wsl/`. CUDA preparation runs a small PyTorch tensor calculation
and reports the device name. Each successful CUDA run must report the same
GPU and a positive peak PyTorch allocation. Inspect the code to confirm
which computations use the GPU. GPU memory has no separate quota.

### Review and run

1. In **研究方向** consider setting **实验阶段模型调用上限** to 12
   (default 6, range 6–16). Environment selection, design, programming,
   repairs, revisions, review and synthesis share these calls. The model
   ledger does not cap downloads, local storage or compute.
2. After team review, select a question in **PI 收件箱**, choose
   **实证实验 · 数据与 GPU** and confirm. Check the proposed device, reasons,
   versions, download estimate, source licenses and file hashes in **实验台**.
   For a language model intervention, for example, check that the proposed
   corpus, model and hardware actually address the question.
3. **批准准备环境** authorizes acquisition, installation and a worker
   self-test. If preparation fails, check the network, disk space and
   worker setup before retrying. Use **退回修改** when available to request
   a different setup, such as CPU instead of CUDA. After preparation,
   review the independent sampling unit, statistical method, threshold
   and complete Python program before **批准试跑**. If the method cannot
   answer the question, request a revision before the first pilot or stop.
4. Inspect the development measurements, logs and review. Each pilot
   permits up to two automatic repairs. **改进后再试** requests a revised
   program for separate approval. Up to three rounds reuse the same
   development inputs and preserve the first successful baseline. Calls
   and budget may run out earlier.
5. **锁定并验证** approves one held-out execution of the tested program.
   A failed or uncertain holdout cannot be retried. Compare the host's
   verdict with the interpretation before **确认归档**. Preserve the project,
   including `study/review/lab/`, for subsequent inspection.

### Where resources come from

The package catalog includes NumPy, SciPy, pandas, scikit-learn, PyTorch,
Transformers and safetensors. The worker fetches the selected wheels and
their locked dependencies from PyPI's file service, plus Bubblewrap from
Ubuntu. It checks file sizes and SHA-256 hashes and uses pip offline to
install local wheels in a dedicated directory. Arbitrary package names,
source builds and model-supplied URLs are unavailable. The Linux cache at
`~/.cache/agentic-research/lab-v1` retains wheels, installed files, the
isolation tool and any staged model. Allow room for both downloaded and
expanded files. The pinned PyTorch stack alone can require over 4 GB of
downloads even for a CPU run.

The application caches each selected dataset and model under the project's
`resources/<id>/`. Only verified artifacts are reused.

| Catalog ID | What the experiment receives |
| --- | --- |
| [`shakespeare`](https://github.com/karpathy/char-rnn/tree/6f9487a6fe5b420b7ca9afb0d7c078e37c1d1b4e/data/tinyshakespeare) | Non-overlapping 768-character blocks of Tiny Shakespeare in source order before sampling. The short trailing block is omitted. Blocks can share a play or cross scenes. |
| [`iris`](https://archive.ics.uci.edu/dataset/53/iris) | Unique, nonblank rows of UCI `bezdekIris.data`. Each CSV row has sepal length and width, petal length and width in cm, then the species label. Sampling is unstratified. |
| [`gpt2`](https://huggingface.co/openai-community/gpt2/tree/607a30d783dfa663caf39e06633721c8d4cfcd7e) | Read-only `/model` with config, tokenizer and safetensors weights for GPT-2 Small. Requires PyTorch and Transformers. |

The program reads a JSON object with `seeds` and `parameters` on stdin.
With a dataset, the host also supplies `records`, one string per seed in
the same order. It samples 8–64 distinct records per split without
replacement across both splits. The program returns one finite baseline
and candidate measurement per seed in the [`observations` format](#checking-the-comparison).
Check for dependence between records and for possible exposure during
model pretraining.

Each run uses an offline Bubblewrap sandbox with a read-only root, package
tree and model, a temporary working directory and a syscall filter. The
limits are two CPUs, 6 GiB of host RAM, 128 tasks, a monitored 128 MiB of
temporary storage and 120 seconds. Source and stdout are each capped at
64 KiB, input at 512 KiB and stderr at 16 KiB. Run trusted code only.
Configured providers can receive programs, output, diagnostics and PI notes.
Keep secrets out of all of them.

### Choose the statistical question before testing

For Docker, configured environments and Hub experiments, the designer
proposes a primary test and one sensitivity check for the same estimand.
In **实验台 → 方案与代码**, inspect the sampling unit, assumptions, effect
direction, threshold, both sets of parameters and the disagreement rule.
Use **退回修改** before the first pilot to request a change. Adding a note
to an approval leaves the registered fields unchanged.

Check that the units are plausibly independent. Several tokens measured
within a passage do not create additional independent passages. The host
orients differences so positive values favor the candidate. Development
results are descriptive. Only the holdout determines the verdict.

| Method | Question and decision |
| --- | --- |
| `paired_bootstrap` | Does the mean improvement reach the absolute target? Apply the [percentile interval rule](#checking-the-comparison) to whole pairs. |
| `paired_t` | Does mean improvement differ from the registered threshold? Check approximate normality of pair differences and sensitivity to outliers. Zero variance gives an inconclusive result. |
| `sign` | Among non-ties, does one arm win more often? The exact binomial test ignores the magnitude of changes. |
| `mcnemar` | For paired binary outcomes (0 or 1), does one arm win more often among discordant pairs? The host uses the exact conditional test. |

The last three tests use two-sided p-values at the registered alpha. A significant difference
in the predicted direction supports the target. A significant reverse
difference counts against it. Other results are inconclusive. Sign and
McNemar require a zero threshold. They report ties separately, use only
non-ties for the win probability and give an inconclusive verdict if all
pairs tie. Their mean change is descriptive.

### Register and verify the analysis

The designer fills in `plan.analysis` before data allocation. The UI
displays these fields for approval. An example for a mean improvement follows.

```json
{
  "unit": "one independently sampled text block",
  "rationale": "Compare the mean paired gain and check sensitivity to the number of draws.",
  "test": "paired_bootstrap", "alpha": 0.05, "resamples": 2000, "seed": 42,
  "sensitivity": {"test": "paired_bootstrap", "alpha": 0.05, "resamples": 10000, "seed": 42},
  "rule": "require_agreement"
}
```

Each two-sided alpha can be 0.01, 0.02, 0.05 or 0.10. Only bootstrap
accepts `resamples` (1,000–50,000) and a host `seed` (0–2,147,483,647).
The host orders whole pairs by sample seed and uses an independent
`Random(seed)` stream for each interval. A check with the same seed and
more draws extends the original sequence. Neither check changes the input
sample. For the mean, vary settings or compare the two mean methods. For
the exact tests, keep the same method and vary alpha.

The metric, direction and absolute threshold are shared. Under
`require_agreement`, different classifications yield an inconclusive
overall verdict. Under `report_only`, the primary verdict stands even
when the check disagrees. Both classifications remain visible. A
sensitivity check cannot rescue an unsuccessful primary analysis or
serve as independent replication.

The protocol digest binds both tests and the rule to the pilot and final
approvals. The measurement program receives only the allocated inputs and
measurement parameters. The host computes both analyses from a single
validated set of final pairs, then supplies the results to the analyst and
records the actual settings and verdicts in the evidence report. No extra
model call, experiment dispatch or manual calculation is required.

In a completed experiment open **正式结果 → 核验封存观测** to verify
the artifacts, PI approvals, program, split and reported scores. Download
the separate JSON receipt to retain both results and the SHA-256 digests
of the protocol and observation output. This operation reads local evidence
without invoking a provider, sandbox or GPU. It leaves the archive intact.
Changing evidence or losing a required file blocks verification.

Historical bootstrap plans used 2,000 draws, alpha 0.05 and seed 42. When
a compatible legacy plan also has a distinct, valid `bootstrap_resamples`
in its program parameters, the review uses that count for a **retrospective**
check with the same alpha and seed, reporting disagreements conservatively.
This does not establish that the second test was preregistered. Other
legacy plans get verification of the original score only. The verifier
does not derive executable settings from free text.

## Hugging Face discovery

Choose **Hugging Face · 自主检索** in a model-backed team project when the
question calls for a model and dataset outside the bundled catalog. The team
searches by repository name, selects one model and one dataset file, then
proposes Python dependencies, a device and a paired experiment.

### Start and review a search

1. From the repository root, run `python -m pip install -e ".[hub]"` in the
   launcher's virtual environment if using the standard-library chat driver.
   The `[models]` extra already includes the required `packaging` dependency.
   [Prepare the Ubuntu worker](#prepare-the-worker) with **CPython 3.10.12**.
   The resolver targets that exact interpreter on Ubuntu 22.04 x86-64.
2. In **研究方向**, allow at least six experiment calls. Twelve leaves room
   for revised searches, repairs or a new proposal. In **PI 收件箱**, select
   the question and set **实验方式** to **Hugging Face · 自主检索**.
3. **确认选题** starts public metadata requests before resource approval.
   Hugging Face receives search terms and repository lookups. PyPI and its
   file service receive project and wheel metadata requests. These lookups
   use no account tokens. Keep sensitive terms out of the topic and PI notes.
   Calls to the team's configured providers remain subject to the project budget.
4. Open **实验台** and expand **候选比较**. Each round uses one or two terms
   per resource type and returns up to three eligible repositories per term.
   If discovery or resolution fails, the team can try one more round within
   budget. For a more targeted search, use **退回修改** when available and
   suggest a public repository ID or a smaller model before the first pilot.
5. Check the selection rationale, files, revisions, download estimate, device
   and **依赖清单**, including transitive packages. Review the publishers'
   license declarations, linked terms and any upstream restrictions on use,
   sharing and attribution. Hashes identify files. They cannot
   establish permission, code safety or scientific suitability.

### Eligible resources

The Hub search accepts public, ungated repositories with a single recognized
[license declaration](https://huggingface.co/docs/hub/repositories-licenses)
in the pinned card matching the Hub license tag. Supported IDs are `mit`,
`apache-2.0`, `bsd-2-clause`, `bsd-3-clause`, `isc`, `cc0-1.0`, `cc-by-4.0`,
`cc-by-sa-4.0`, `cdla-sharing-1.0`, `cdla-permissive-1.0` and
`cdla-permissive-2.0`. Missing, custom or ambiguous declarations are rejected.

- **Model.** One native Transformers architecture with root-level
  `config.json` (up to 1 MiB), `tokenizer.json` (32 MiB) and a single
  `model.safetensors` (2 GiB). Loading uses local files in `/model`.
  Repository code, pickle weights and sharded checkpoints are unsupported.
- **Dataset.** One UTF-8 file up to 32 MiB. Up to 20 compatible files appear
  per candidate. Text (`.txt`) yields consecutive 768-character blocks and
  drops the short tail. Blocks may cross documents. CSV (`.csv`) requires
  unique column names in the first row. Each nonblank JSON Lines (`.jsonl`)
  record must be a nonempty object. Both tabular formats yield JSON object
  strings. Keep each serialized record within 7,600 JSON-escaped
  characters and supply 8–64 distinct records per split. Limit physical CSV
  and JSONL lines to 16,384 characters and the pool to 250,000 unique rows.
- **Packages.** The team requests up to 12 distribution names including
  `torch` and `transformers`. Bundled versions stay pinned. New dependencies
  need stable compatible wheels from public PyPI, hashed wheel metadata and
  a recognized license expression. Resolution can stop on conflicting pins.
  No source builds, package extras or custom URLs are supported. The limits
  for new wheels including transitive dependencies are 12 wheels, 128 MiB
  each and 512 MiB combined. Extraction is limited to 1 GiB and
  30,000 entries. Wheels needing installer scripts, `.data` layouts or
  `.pth` files are unsupported.

### Approve preparation and preserve evidence

**批准准备环境** authorizes file downloads, installation and the worker
self-test. The host rechecks the approved Hub commits and manifests, verifies
Git blob IDs or LFS SHA-256 digests and records SHA-256 for the acquired files.
New wheels are verified and unpacked without running build hooks. Review
packages carefully because imported code runs inside the experiment sandbox.

If preparation fails, check connectivity, disk space, the worker and GPU
before approving another attempt. Use a new proposal for changed resources.
The self-test checks the device, installed versions, architecture and
tokenizer. The model still has to fit the [worker limits](#where-resources-come-from).
CUDA targets NVIDIA on WSL2 and has no separate video memory quota.

Follow [the pilot and lock steps](#review-and-run) for the offline Bubblewrap
program. **批准试跑** authorizes development. **锁定并验证** authorizes a
single held-out execution. Preserve `resources/hub-<version>/` and
`study/review/lab/` with the project. The latter contains
`registry-<version>.json` for the search, candidates and locked selection,
`environment-<version>.json` for provisioning evidence and
`split-<version>.json` for the assigned inputs. These records can include
dataset excerpts and PI notes. Keep them private unless sharing is permitted.

## Isolated Python experiments

Choose this route for simulations and algorithm comparisons that can generate
paired observations with the Python 3.11 standard library. External datasets,
additional packages, GPUs and live services are unavailable. Keep simulated
findings separate from real-world evidence.

Start a trusted local Docker engine in Linux container mode. Make the Docker
CLI available on `PATH` and prepare a trusted local `python:3.11-slim` image
before selection. To fetch it yourself, run `docker pull python:3.11-slim`.
Xunzheng never pulls an image or falls back to host Python.
It checks the engine, image ID and isolation policy again before each run.
If setup failed, correct the local environment and choose **重新检查环境**.

1. In **研究方向** set **实验阶段模型调用上限** before creating a model
   team project. The Study budget (`agent_calls`) defaults to 6. Consider
   12 for iterations (range 6–16). Design, coding, repairs, revisions, review
   and final analysis share this allowance. Project, group and member dollar
   limits still apply.
2. In **PI 收件箱**, select a question and **通用隔离实验 · Docker**.
   In **实验台**, check the hypothesis, controls, sampling method, metric,
   units, direction, minimum improvement, parameters and complete source.
   Before the first pilot, use **退回修改** with a note to request a new
   design, or **搁置** to stop.
3. **批准试跑** authorizes one development round, including up to two
   automatic code repairs and retests after execution or output errors.
   Inspect each version, diagnostics, paired values and review. Choose
   **改进后再试** to revise the implementation under the same plan and
   approve the new program separately. Up to three rounds share development
   seeds. The first valid baseline must stay identical for every seed.
   Budget limits can reduce the available repairs and rounds.
4. After a successful pilot and review, **锁定并验证** seals the tested
   program, settings and criterion for one run on separate seeds. A failed
   holdout cannot be repaired or repeated. An uncertain dispatch blocks
   replay. Check the computed result against the separate interpretation
   before **确认归档**. This route ends with an evidence archive.

Each attempt uses a fresh non-root container with networking disabled,
no host directory mounts, a read-only root and 32 MiB of temporary space.
The limits are one CPU, 256 MiB of memory, 32 processes and 30 seconds.
Approve only code and repair workflows you trust. Containers offer limited
protection against hostile code. Configured providers may receive source,
diagnostics, observations and PI notes. Keep credentials and sensitive data
out of them.

### Checking the comparison

Each split has 8–64 distinct seeds. On stdin the program receives a JSON
object containing a `seeds` array and a flat `parameters` object with up to
32 entries. It must write exactly one JSON object containing only an
`observations` array to stdout. Each row contains an integer `seed` and
finite numeric `baseline` and `candidate` measurements. Every assigned seed
must occur once. Source and stdout are each limited to 64 KiB. Diagnostics go to stderr
(16 KiB). Check that both arms use the same inputs and that each seed
represents an independent pair. Output validation cannot establish this.

The host averages candidate minus baseline for higher-is-better metrics
and reverses the subtraction for lower-is-better metrics. The host applies
the [registered tests](#register-and-verify-the-analysis) only to the holdout.
For bootstrap, the host uses the central percentile interval at the chosen
confidence level. Improvement must reach the registered threshold in the metric's own
units, or be strictly positive for a zero threshold. If the lower bound
meets that rule, the result supports the hypothesis. If the upper bound
falls short, the result does not support the hypothesis. Otherwise the
result is inconclusive.

Keep `study/review/lab/` with the project. It records the selection, protocol,
seed split, programs, dispatch records, outputs, reviews and final report.
Use **实验台** to inspect the evidence, including failed attempts.

## First-letter intervention lab

This optional path tests one question. Does controlling for the answer letter
and prompt length reduce the gap between probe predictions and measured
edits by at least 50%? It uses a dedicated local model adapter.

Install the extra packages and prepare about 700 MB of data in advance.
The download is explicit. The experiment itself loads only local files.

```bash
python -m pip install -e ".[models,experiments]"
python -m agentic_research.sae_backend "$HOME/Xunzheng/weights/gpt2-sae"
python -m agentic_research.sae_backend --verify-only "$HOME/Xunzheng/weights/gpt2-sae"
```

These commands work in PowerShell and Bash. Alternatively set
`XUNZHENG_SAE_DIR` to the directory containing all five files before
launching. The adapter checks sizes and SHA-256 hashes for a fixed
[GPT-2 Small](https://huggingface.co/openai-community/gpt2/tree/607a30d783dfa663caf39e06633721c8d4cfcd7e)
and [residual SAE](https://huggingface.co/jbloom/GPT2-Small-SAEs-Reformatted/tree/57d08a4fd333fbf18caf3fbea63ceeb88e2f50d9/blocks.7.hook_resid_pre).
It uses float32 on the first CUDA device when available, otherwise CPU.
Keep the same environment and device through the experiment.

1. Open a discovery project at **PI 收件箱**. Select the matching question,
   choose **首字母实验 · GPT-2 Small + SAE** and confirm. This option requires
   the extra packages and local files. The designer receives the selected card, cited
   notes, relevant objections and PI guidance. It checks compatibility,
   proposes controls and chooses a size and initial step within limits.
2. In **实验台** inspect the protocol and source. The experimenter writes two
   functions for the pooled and within-cell slopes and the central difference.
   An arithmetic interpreter checks the syntax and outputs against reference
   calculations. The adapter owns all model access, edits and sampling.
   This mode requires no permission to execute arbitrary programs.
3. Return the design with a PI note, confirm the primary analysis and
   approve **批准试跑**, or stop. The PI's choice controls the computation.
   Resolve any differences from the narrative before the first measurement.
   Development uses the highest-ranked direction. A reviewer sees diagnostics
   and recommends a different step. Each iteration needs PI approval. Only
   the step size may change. The project, member and group spending limits
   apply. The Study also counts each design, code attempt, review and
   analysis against its call budget. Revisions and repairs can reduce the
   number of available pilots. Local compute has no dollar estimate.
4. **锁定并运行留出集** is available after a valid pilot. It seals the exact
   code, settings and fitted directions. A dispatch receipt precedes the
   first measurement. Restarting can reuse completed evidence but cannot
   retry a potentially dispatched evaluation. A changed file or uncertain
   request blocks progress. Pause applies between measurement batches.
5. Inspect measurements, the computed verdict and a separate model
   interpretation. Confirm archiving or stop. The lab produces a research
   record without drafting a paper. Reopen the experiment with the project's
   **实验台** button. Keep the full project together and inspect
   `study/review/lab/` locally. `agentic-research study-audit PATH/TO/study`
   checks recorded file hashes. The project serves only selected records.

### Reading the measurements

Each split has 16 to 32 distinct words per cell in A/B × short/long.
The prompts contain four or fourteen balanced demonstrations, so their
content also varies. The outcome is the next-token logit of space-prefixed
A minus that of space-prefixed B. At the last position before block 7
(zero-based), the adapter centers the residual for SAE encoding and adds
signed decoder vectors directly to the original residual for intervention.
The four largest absolute pooled slopes among features with at least three
positive activations and non-negligible variation per development cell
determine the direction set. Demeaning within cells gives a common adjusted
slope. Predictions use the signed edit times the fitted slope.

A pilot costs up to five batches and the final costs seventeen. A batch
is one intervention condition across all cells, internally split by
length and device batch size. At most three pilots and one final fit
within 32 batches. A batch taking over 30 seconds blocks further
measurements once it returns. The worker cannot preempt an active kernel.

The error reduction is one minus the ratio of adjusted to pooled mean
absolute error, averaged over prompts, directions and the selected edits.
In full-dose mode the primary comparison uses ±ε, reports ±ε/2 separately
and checks derivative stability within every cell of every direction.
In joint mode the primary comparison weights all four edits equally and
checks stability over all prompts for each direction. Neither mode can be
changed after the first approval.
The interval resamples prompts 2,000 times within cells, keeping all paired
measurements together. A lower bound of at least 50% supports the threshold,
an upper bound below 50% rejects it. Other intervals or failed diagnostics
are inconclusive. Check A/B accuracy above chance, activation variation,
resolvable responses and a maximum relative central difference discrepancy
of 25%. The interval is conditional on the fitted directions and prompt
templates. Error reduction alone cannot identify a causal mechanism.

## Run a model project

Use a [local brief](pipeline.md) with at least one source and six Study
calls. Alternatively use a topic and an explicit arXiv query to retrieve
metadata and abstracts, or point `--ideas` at a completed [ideate](ideate.md)
directory. These are separate starting modes. A model run can transmit the
topic, source text, PI notes and experiment context to the configured
providers and incur fees. Only use trusted configurations and authorized data.

```bash
agentic-research workspace --brief ../brief.json --models ../routes.json --max-usd 25 --holdback-usd 3 --directory ../study-a
agentic-research workspace --topic "Position effects in proposal review" --arxiv-query "all:position AND all:bias" --limit 5 --models ../routes.json --max-usd 25 --directory ../study-b
agentic-research workspace --ideas ../ideas --models ../routes.json --max-usd 25 --directory ../study-c
```

The normal path reads sources, checks exact quotes, proposes three questions,
rotates anonymous labels for three ballots and asks the PI to select, revise,
reread or stop. Supplementary reading uses the frozen corpus and a two-dollar
reservation ceiling. It does not fetch new papers. A chosen question proceeds
through a targeted literature review, gap check, hypothesis and experimental
design. A gap check can stop the study.

An imported Arena comparison starts at PI review without regenerating ideas
or re-running its jury. Check the original proposals and ranks against four
peers. Each question combines the original problem and insight. The excerpt
is the beginning of the first cited summary. These are paraphrases. Review
the original papers before relying on them. A revision starts a fresh panel.
Earlier spending is not inferred from the imported files.

The conventional campaign requires separate host execution permission.
Inspect `study/experiments/*/input/`, then stop the server and explicitly
enable execution if appropriate.

```bash
agentic-research workspace --resume --models ../routes.json --directory ../study-a --allow-execution
```

The PI must still approve the saved design in the browser. This grants
permission to run local evaluators and subsequent candidate programs. They
run with your account's privileges. Use a trusted, isolated environment.
There is **no sandbox**. No automatic publication is performed.

### Model routes

A minimal `routes.json` for an unauthenticated local Chat Completions server
can use the standard-library transport. Replace the model ID with one served
locally. The endpoint must accept JSON object mode and an output token limit.

```json
{
  "profiles": {
    "local": {
      "provider": "compatible", "base_url": "http://127.0.0.1:11434/v1",
      "model": "LOCAL_MODEL_ID", "input_per_million": 0,
      "output_per_million": 0, "max_output_tokens": 8192
    }
  },
  "default": "local"
}
```

Install `python -m pip install -e ".[models]"` for the native OpenAI,
Anthropic and Google adapters. The example below uses **illustrative rates**.
Replace every ID and rate with approved values before starting. Configure
keys in the process environment. Never put secret values in the JSON file.

```json
{
  "profiles": {
    "reader": {"provider": "google", "model": "GOOGLE_MODEL_ID", "api_key_env": "GEMINI_API_KEY", "input_per_million": 1, "output_per_million": 5, "max_output_tokens": 8192},
    "planner": {"provider": "openai", "model": "OPENAI_MODEL_ID", "api_key_env": "OPENAI_API_KEY", "input_per_million": 2, "output_per_million": 10, "max_output_tokens": 16384},
    "critic": {"provider": "anthropic", "model": "ANTHROPIC_MODEL_ID", "api_key_env": "ANTHROPIC_API_KEY", "input_per_million": 3, "output_per_million": 15, "max_output_tokens": 8192}
  },
  "default": "planner",
  "roles": {"literature": "reader", "review": "critic", "synthesis": "planner"},
  "judges": ["reader", "planner", "critic"],
  "role_limits": {"judge": 5000000}
}
```

Profiles use USD per million tokens and a per-request output limit.
`role_limits` use integer **micro-USD** across the project. The three judges
above share a five-dollar ceiling. Use a dedicated `api_key_env` for each
authenticated compatible provider and HTTPS off loopback. The config is
bound to the project. Supply the same file on resume. Environment credentials
are read at dispatch. Repeated judges using one model may share biases.

### Accounting and recovery

The ledger reserves against the project cap and role limit before dispatch.
The estimate uses serialized byte length plus overhead and the output cap.
Reported tokens settle at configured rates, rounded up to a micro-dollar.
An optional catalog estimate from genai-prices is recorded separately for
native adapters. Provider tokenization, caching, tiered prices and external
tools can produce a different invoice. Set provider-side controls separately.

Open the budget panel for settled, reserved, unknown and protected amounts,
role totals and the latest 100 attempts. A PI increase changes the project
cap only. The holdback protects synthesis. Unknown paid usage freezes further
dispatch. A charge beyond a reservation requires an explicit increase before
further spending. The model router makes one attempt. Any eligible retries
in the existing Taste workflow reserve separately.

Use `research --models ../routes.json --project-budget ../study-a` with the
usual research inputs to charge a separate headless run to an existing
model project. The pinned `ideate` and `taste-ablation` commands can also add
`--project-budget ../study-a` while keeping their own required spending caps
and fixed benchmark models. Simulated projects cannot fund paid requests.

If a worker dies, do not manually delete reservations. Check
`Budget.open(project_path).unresolved()` in `agentic_research.budget`.
After stopping every attached worker, `recover(include_shared=True)` marks
abandoned holds uncertain. Only reconcile a known charge with
`settle(attempt_id, amount_in_micro_usd, tokens=reported_tokens)` after
checking the provider receipt. Reconciliation does not replay interrupted
work. A partially dispatched stage or experiment with uncertain state
remains blocked. A panel request explicitly refused before dispatch can
continue after a budget decision.

## Write a paper from a completed experiment

Open a completed team project in the library. The writing desk is available for
isolated, configured and Hub paired experiments. The original experiment stays
closed. Its selected question, archived passages, protocol, paired values and
statistical receipt supply the paper. A historical sensitivity calculation is
labelled retrospective. No dataset access or experiment worker is required.

1. Inspect the evidence and model destinations. The PI starts writing explicitly.
   Archived graphical projects need fresh session credentials for the participating
   profiles. Only anonymous loopback services can omit the key. The selected
   models receive those evidence fields, research strategies, manuscript content
   and relevant feedback. Keep confidential material out of PI notes.
2. The team's writer drafts eight sections. The first three judges receive the
   same draft in separate contexts and check sources, methods and inference.
   They can share a model. The writer answers each report and revises, followed
   by another independent panel. The desk shows each version, citations, reviews,
   responses and the current step. Model reviews are internal assessments.
3. Inspect the final draft. The PI can request one additional round with reasons,
   stop, or approve local export. A rejection blocks approval. Outstanding
   revision requests require a written rationale for approval. Stopping prevents
   new calls and discards an outstanding reply. Requests already sent may cost money.
4. Download the ZIP for HTML, Markdown with both SVGs and a JSON history with
   paired values, source excerpts, versions, reviews and PI notes. Treat it as
   private. Print the HTML to PDF in a browser. No submission is performed.

The separate paper.json journal and the existing project budget record this work.
Writing uses the closing reserve, while reviews require unreserved funds. Project,
role and member limits still apply. A normal run takes eight calls. A further round
takes four. The desk caps all attempts at sixteen including corrections and retries.
After interruption, check the ledger before explicitly resuming the unfinished step.
Automatic checks enforce citation targets, literal passage matches and selected
claim constraints. They cannot establish semantic entailment or novelty. A local
reading note supports attribution to that note only. Changes to the verified inputs
or rendered draft block export.

For new manuscripts, quotations from the initial discovery round also link
to their positions in the saved extraction. Open the citation or the claim
in **逐条核证** to inspect it in context. A partial extraction is labelled
as such. Offsets refer to the retained text, which can differ from the
publisher's page layout. Older manuscripts keep their original excerpt
bindings and approved files. The ZIP omits full article bodies.

### Investigate missing literature while writing

The paper desk offers a separate PI authorization for online research before
drafting, at a review decision or after a local approval. Ordinary writing and
opening an archive never start retrieval. A new cycle preserves the previous
paper.json and the study. Until the PI approves a new version, downloads still
refer to the original approved version, if any.

The writer audits the current manuscript and can defer writing to investigate a
gap. Independent reviewers check attribution and the novelty claim. Only after
all three reports arrive can a review request trigger another search. A new
source goes through revision and a fresh panel before approval. A finding marked
unsupported or overstated blocks approval. Unresolved searches or uncertain
audits require an explicit explanation for approval. Missing experimental
measurements cannot be filled by retrieving literature.

The first configured reader selects papers, examines the extracted text in
order and compares the question, method and result with the nearest work.
Full text means all retained article-body chunks from a complete HTML or PDF
extraction. Extraction can still lose equations, images or layout. Failed,
partial and abstract-only retrievals cannot supply new full-text citations.
The literature tab shows search terms, candidates, reading progress, exact
passages and competing interpretations. When a follow-up question names an
existing full-text citation, the reader also revisits the archived article
for missing definitions and counterexamples. New passages are checked against
the same text and added only to later drafts. In the citation tab select a manuscript
version and jump to the quote in its archived article. Coverage is bounded and
cannot establish priority.

Each project supports one opt-in supplement with up to two rounds, four public
keyword searches, four article retrievals and forty additional model attempts.
Search uses arXiv and may fall back to Hugging Face Papers. The public services
receive search terms or paper identifiers. Keep sensitive material out of
research prompts. The configured models receive the relevant project evidence,
and the reader model receives article text. Authors and reviewers also get up to
220 characters on each side of an extracted passage to check for qualifications
across sentence breaks. These windows stay out of the export. Reader and reviewer calls need
unreserved funds. Each step checkpoints locally in paper-research.json, including
retrieved texts. Resume requires fresh authorization after interruption. Keep
the journal private. The export retains citation positions, article digests,
short extracts and comparisons, excluding full article bodies.

### Independent reviewer searches

At a manuscript decision or after local approval, open **独立审读**. Choose
one of the project's saved model profiles and a single-line search strategy
for each of the three seats. Set up multiple providers when creating the
project if you want different models. Using the same model is allowed and
can leave correlated blind spots. Check the destinations and authorize the
investigation as PI. Each seat uses its own model for planning, selection,
reading, comparison, reporting and the subsequent manuscript check.

The seats run in sequence. Each starts with the submitted prose, bibliographic
identifiers and study measurements. A reviewer cannot see the other reviewers'
notes, queries or recommendations. The desk flags paragraphs without a prior
comparison of the same text and references named in correction requests with
uncertain or unsupported citations. The reviewer chooses a paragraph, then
searches public indexes or reopens the cited article from the archive. A
reread starts with the complete extracted text and an empty notebook. Only
after reading the cited version can the reviewer compare its own findings
with the submitted quotation and surrounding text.

After each batch the reviewer reassesses coverage, can change keywords and
seek competing explanations, or can ask the PI for help. Partial extractions,
failed requests and background readings cannot establish coverage. Two
reviewers can independently find the same article. A comparison with a
different paper or another version cannot resolve a disputed attribution.
Automatic completion requires a comparison for each target paragraph, direct
checks of disputed sources and no outstanding counterevidence. These checks
track evidence links. The scientific judgments are still fallible.

Set a positive integer allowance per reviewer before starting. A model
attempt, public keyword search or article retrieval consumes one point before
dispatch. There is no fixed number of rounds. A batch can use one or two
queries and select up to two papers. Opening a stored article consumes no
network points. Each model request, including a retry, also draws on the
existing member, role and project budgets. The three independent reports,
revision, follow-up reviews and one optional PI revision have a separate
reserve of up to 22 model attempts including corrections. Points do not
increase the available money.

In **PI 决策**, inspect open paragraphs and disputed citations. When a seat
runs out of points, finds counterevidence or cannot make progress, the other
seats can finish first. Choose **追加额度并续查** to fund only the waiting seats
and provide new guidance. Keep other seats' findings out of this message.
Choose **保留缺口并修稿** to end retrieval and explain the limitations to the
author. Only completed comparisons can be used. After an interruption, check
the ledger and explicitly resume. In-flight requests can incur charges. A
previously completed search or article chunk is not dispatched again.

All three reports are released together. The matrix covers paragraphs of the
submitted related work, discussion and conclusion. A paragraph counts once if
at least one reviewer links it to a verified external source, including a
qualification or contradiction. An empty cell indicates no recorded comparison.
Article counts use distinct arXiv IDs. The revised bibliography combines
identical archived articles while preserving each seat's passage locations.
The author answers all three reports, then each reviewer checks the revision
with its own report and the submitted references. A rejection, unsupported
attribution or overstated novelty at this stage blocks approval. A PI rationale
is required for coverage gaps, counterevidence or reservations. The PI may
return the manuscript once for another revision.

The workspace sends public keywords and identifiers to arXiv or Hugging Face
Papers. The selected models receive study material and article text. Keep
the local paper-independent.json and paper-adaptive.json checkpoints private.
The desk reserves space for final reports when the adaptive checkpoint reaches
56 MB. Earlier approved downloads and version-specific citations remain
available until the PI approves the new export. The study stays sealed.
Older clients that omit the allowance on a first investigation retain their
original single-batch authorization. Continuing a panel requires an allowance.

### Checking individual claims before review

The writing desk requests a separate claim allowance when starting a paper,
supplementing the literature, commissioning reviewers or requesting a revision.
Open **逐条核证** to check the current manuscript. From an earlier approved or
pending draft, choose **PI 决策**, give a reason and authorize a new check.
The desk keeps the last approved download until a new version passes review
and receives PI approval. The experiment remains sealed.

The writer checks the title and all eight prose sections in batches of up to
eight sentences. Each sentence lists its permitted passages. If a citation
fails validation, the desk retries the affected batch in smaller groups of
consecutive sentences with the same references. Each request uses a claim
point. The desk saves the batch boundary if the allowance runs out. Each
sentence must be covered in order, including punctuation. A compound sentence
can link different assertions to different passages of the same paper. The
host resolves the passage text, location and article digest. Study claims
point to the approved protocol or recorded observations. Numerical summaries,
tables and figures still come directly from the verified study. The model
judges whether the text warrants each assertion and how to split it. These
judgments can be wrong even with complete sentence coverage.

Unresolved or contradicted claims block handoff. The writer can narrow the
text, request PI guidance or, with network authorization, search and read
more articles. In archive-only mode the writer must work with existing
material. After correction the entire candidate is checked again. Reviewers
receive the submitted assertions and their exact evidence, without the
writer's verdicts. Search by sentence ID, words or source in **逐条核证**.
In the exported HTML, select a sentence and expand its evidence entry.
The Markdown appendix and history retain the mapping as well.

Each check, planning or repair request, reading model attempt, public query
and article retrieval costs one claim point. The desk records attempts before
dispatch, including retries. Drafting and peer review retain separate limits.
A standalone check allows up to six subsequent review attempts and one PI
revision with up to eight writing and review attempts. Monetary limits still
apply. When points run out, the PI can add points and guidance or stop.
Keep the local paper-claims.json checkpoint private. It can include full texts
and rejected drafts. Older clients without claim authorization keep their
original workflow. Once a project starts claim checking, new drafts require
an explicit claim allowance.

## Browser regression check

With Playwright and Chromium available, start a fresh demo and supply its
printed URL to the local check. It makes decisions and completes that demo.

```bash
node tools/xunzheng/verify-workspace.cjs "$WORKSPACE_URL" RQ2
```

Set `PLAYWRIGHT_PATH` or `CHROME_PATH` if using a separate Playwright
installation or browser executable. The check refuses model projects.

Run `node tools/xunzheng/verify-paper-handoff.cjs` to exercise the transition
from the experiment to the paper desk with offline browser fixtures.
`python -m pytest -q tests/test_topic_to_paper.py` covers the corresponding
project lifecycle with fixture literature, model responses and an in-process
measurement function. Both checks run without provider credentials.
