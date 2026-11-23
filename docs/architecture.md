# Architecture

## First-version scope

The first version is a serial, local Python campaign state machine with no runtime
package dependencies. Its core is deliberately kept in one module, with small
contract and process helpers. The CLI, driver adapters, examples, and report renderer
surround that core. The design supports incremental search and a separate finalization
step; it does not implement a distributed research service.

## Workflow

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
independent reviewers, baseline/ablation stages, and bounded parallel workers.
Preserve the state machine's evidence identity, persisted budget reservations, and
one-way final-selection boundary when extracting modules or adding concurrency.
Research-quality evaluation requires its own tasks and controls beyond software tests.
