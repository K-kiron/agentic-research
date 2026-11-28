# Architecture

## Scope

The package has two serial local state machines, with no runtime package dependencies.
`Study` owns the outer research workflow; `Campaign` owns one experiment's bounded
candidate search and sealed final comparison. Study composes campaigns rather than
inheriting their lifecycle. CLI commands, driver adapters, contracts, fixtures, and
HTML report renderers surround these engines. This is not a distributed research service.

## Study workflow

```text
dated brief + source snapshots
  -> questions (selection + importance) -> literature -> gap decision
  -> proposal (expected contributions + mechanisms) -> experiment design
  -> execute each planned Campaign -> frozen execution evidence registry
  -> synthesis (RQ answers + contribution assessments) -> study-report.html
```

The six research roles are `questions`, `literature`, `gap`, `proposal`, `design`,
and `synthesis`. They implement eight reasoning steps; execution sits between design
and synthesis. A study with no selected question or a `stop` gap is `rejected`.
Insufficient literature or a `revise` gap is `revision_required`. Neither may execute.
Accepted plans materialize task and Python source files for each experiment without
running them. Explicit execution creates child campaigns with independent budgets.

The source corpus is supplied by an operator or adapter. Creation snapshots UTF-8 text,
source IDs, titles, URLs, dates, and an `as_of` boundary. Literature quotes must occur
exactly in these source bytes. Date and identity metadata are supplied provenance,
not verified publication records. Coverage decisions and literature interpretations
remain judgments; this implementation does not retrieve publications or establish
that a bibliography is complete or current.

Each hypothesis references one selected question and one matching gap. The design
must cover every hypothesis and include a comparison. It records controls, ablation,
uncertainty, confounders, success/failure rules, and an analysis plan. A nonempty
ablation rationale can explain non-applicability; the validator does not prove
experimental adequacy or require every design to run a separate ablation.

After execution, `evidence.json` records every planned experiment once, its status,
child state hash, and finalized baseline/selected observations. Failed experiments
remain visible even with no observations. The study tracks child state/artifact
hashes and seals the registry before synthesis. Answers must include every hypothesis
for their RQ and all experiments testing those hypotheses. Supported or not-supported
answers require complete, correct final tests and all their final observations.
Inconclusive answers may retain partial relevant evidence. Each hypothesis receives
one contribution assessment; proposed contributions are never automatically promoted
to established findings. These contracts enforce traceability, not semantic truth.

Study requests include accepted documents and stage instructions. Child campaign
requests may include snapshotted `research_context` with questions, hypotheses, and
experiment rationale. Final evaluator code and final seeds are excluded from search
payloads. Synthesis receives a redacted design and sealed evidence; final observation
seeds are then available as measured evidence. This protocol boundary is not filesystem
isolation.

### Study persistence and failure states

The study retains `brief.json`, `sources/`, immutable accepted `phases/` requests and
responses, `experiments/ID/input/`, child `experiments/ID/run/`, `evidence.json`, and
`conclusion.json`. `state.json` records tracked hashes, driver identity,
references to accepted documents and experiment records, pending reservations,
and outer research-call usage. Failed stage responses
and errors are retained for inspection and are not accepted documents.

Planning can pause after a requested number of stages. Calls are reserved before
dispatch, and failures consume budget. A recovered in-flight reservation becomes
`interrupted`; unknown work is not replayed. Validation failures become `blocked`.
`STOP` is checked before research calls and each child agent/evaluator dispatch. The six outer research
calls and child experiment budgets are independent; neither measures tokens or dollars.
Complete synthesis is idempotent and cannot rerun final tests. A changed corpus,
research question, or design requires a new study, with old results treated as
exploratory context rather than untouched confirmation.

Reports call audit before rendering. An audit detects changed tracked bytes while
the manifest is intact; it does not attest provenance or protect against an operator
changing both state and files. The report escapes model prose, restricts source URLs
to HTTP(S), and links existing local evidence only within the study directory.

## Campaign workflow

```text
validate task -> snapshot sources -> evaluate baseline
    -> reserve cycle -> ideate -> implement -> evaluate -> review
    -> record outcome -> optionally promote -> repeat within budget
    -> seal selection -> final baseline/selected evaluation -> evidence report
```

Creation snapshots the task, baseline, and evaluator sources into the run directory.
The baseline must be valid before search spends agent calls. Search seeds and final
seeds are nonempty, unique, and disjoint. The task declares score direction, rubric
IDs, evaluator timeout, and independent limits for cycles, agent calls, search
evaluations, and final evaluations.

Each search cycle makes three separate driver calls: `ideate`, `implement`, and
`review`. Separation makes the roles and their outputs inspectable; it does not
guarantee statistically independent judgments when one driver serves all roles.
The evaluator runs the proposed candidate for each search seed. Review receives
the idea, candidate source, and measured evaluation summary.

Only a correct, review-accepted, strictly improved candidate may replace `best`.
Contract completion additionally requires the idea's target rubrics to pass.
Both decisions are retained, so a completed experiment need not be an improvement.
Score aggregation uses the mean over the declared seeds and respects `maximize`
or `minimize`; it is not a statistical significance test.

## Trust and execution boundary

This is a harness for trusted, cooperative local processes, **not a security
sandbox**. Evaluators and candidate code are Python programs. External drivers are
user-selected commands. They run with the host account's filesystem and process
permissions. Omitting final-evaluation fields from a JSON request prevents accidental
disclosure through the protocol; it does not prevent a hostile process reading
local files. Separate working directories and hashes do not provide isolation.

Commands use argument lists with `shell=False`, bounded subprocess timeouts, and
process cleanup. These constrain ordinary failures, not hostile code. Use only
trusted programs; stronger containment needs a separately designed executor.
No model provider or credential is required for the scripted demonstration.

## Contracts and persisted evidence

The task is JSON with `version: 1`. Paths in the input task resolve relative to that
file; retained artifact references are relative to the run directory. Contract
validation rejects invalid types and nonfinite numeric values. Seed lists contain
integers; booleans are not numeric seeds or budget values.

Evaluator invocation:

```text
python evaluator.py --candidate candidate.py --seed N --output result.json
```

The result object contains `correct`, finite `score`, every declared `rubrics` entry
as a boolean, and numeric `metrics`. Completed evaluations retain their seeds,
result/log paths, and hashes. Timeout or output-limit failures retain an error record;
their partial process streams are not retained. Partial/failed evaluator artifacts
remain in the manifest and report index even without an aggregate score.
Candidate records retain source path, SHA-256, and search summary.
The report links quantitative summaries to those retained results rather than to
driver prose. Schema validation checks representation and consistency; evaluator
quality remains a task author's responsibility.

The state records status, driver identity, used budgets, baseline, cycle history,
best candidate, final results, and errors. Cycle records distinguish the idea,
candidate, review, contract completion, promotion, and failure. Keep failed or
unscored attempts visible; they are not measured scientific losses.

## Persistence, interruption, and final selection

The host persists reservations before dispatching calls or evaluations. A failed
or interrupted operation still consumes its reservation; resume must not reset
usage or silently repeat work whose outcome is uncertain. Atomic file replacement
and an operating-system-released lock serialize state changes. A stop file is
checked between bounded operations rather than interrupting arbitrary code mid-write.

Source hashes are checked around evaluation and before promotion/finalization.
Campaign audit checks the artifact manifest and re-aggregates each recorded
evaluation from validated result JSON, using the frozen task's seed order and
rubric IDs. Each result reference must point to the expected phase, candidate
role, and seed, with a matching manifest digest. The selected search record must
agree with its audited summary and candidate artifact, and the frozen final
selection must refer to that record. Campaign reports and Study evidence capture
use the state snapshot they audit. Incomplete evaluations can retain artifacts
without a score, and a measured correctness failure remains reportable.

Finalization irreversibly ends search and freezes the selected candidate before
running final seeds against both baseline and selection. Further search is refused,
including after final-evaluation failure. Repeated finalization must not repeat
held-out evaluations or choose a different candidate. Immutable selection here
means the harness rejects changed artifacts; the local filesystem is not tamper-proof.

Budget counts measure dispatches and per-seed evaluations, not monetary costs.
Unknown model usage or price remains unknown. An agent-call budget alone cannot
bound tokens or external charges inside an arbitrary driver.

## Extensions

The external command driver receives one JSON request on stdin and returns one JSON
object on stdout. This is a provider-neutral adapter contract, not a compatibility
claim for a particular agent CLI. Protocol details and examples belong in the user
guide. The scripted driver exercises the same role boundary without network calls.

Future work can add isolated executor backends, richer experiment artifacts,
independent reviewers, externally verified retrieval, and bounded parallel workers.
Preserve the state machine's evidence identity, persisted budget reservations, and
one-way final-selection boundary when extracting modules or adding concurrency.
Research-quality evaluation requires its own tasks and controls beyond software tests.
