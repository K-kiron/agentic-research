# From a research direction to a testable question

Use `agentic-research research` for a single study with question screening.
Start with a small question a self-contained Python experiment can answer. Say
which decision depends on the result, what data are available and which outcome
would change your mind.

## Try a complete run offline

```console
agentic-research research --demo --directory ../taste-run
agentic-research study-audit ../taste-run
```

Open `../taste-run/study-report.html`. Compare the objections with the decision,
then follow the observations from `manuscript.md` back to the recorded results.
Use a fresh directory for every new run. Keep the whole tree together for links.

The demo scripts the question cards, ballots and candidate policies. It runs
Python evaluators on 415 archived [rTaste records](taste-benchmark.md), without
retraining the original models. The objective defaults to `good_bno`. Try
`--objective event` to see how a different definition of success changes the
conclusion. The demo uses a fixed budget of four cycles and 26 evaluations.

## Plan with a model

For a first test, run a [compatible chat server](model-driver.md) on
`http://127.0.0.1:11434/v1`. Replace `MODEL_ID` with an installed model that
supports JSON responses. The following command uses the synthetic notes in
the source checkout. For research, replace them with a
[dated brief and local sources](research-workflow.md#prepare-a-dated-brief-and-source-corpus).
Reserve six study calls in the brief, including one for synthesis.

```console
agentic-research research --brief src/agentic_research/fixtures/study-brief.json --model MODEL_ID --max-cycles 1 --max-evaluations 12 --directory ../plan
```

Alternatively, send a public query to arXiv and plan from the returned abstracts.

```bash
agentic-research research --topic "Can rotating proposal order reduce selection bias in a simulation with known merits?" \
  --arxiv-query 'ti:"research taste"' --limit 3 --model MODEL_ID --directory ../abstract-plan
```

Only the query and retrieval settings go to arXiv. The model receives the topic,
source texts and task context. [Snapshot the abstracts first](retrieval.md) to
review or supplement them before sharing with a provider. Exact quotations
establish substring matches. Check whether the passages justify the claims.

For OpenAI, supply `--base-url https://api.openai.com/v1` with an accessible
model and provide `OPENAI_API_KEY` through your environment. The CLI does not
load env files automatically. For a different authenticated provider, specify
a dedicated variable by name with `--api-key-env`. Keep values out of commands.
Chat connects directly by default. Use `--use-env-proxy` for an HTTPS endpoint
through an HTTP CONNECT proxy configured via `HTTPS_PROXY`.

For an installed and authenticated Codex CLI, replace `--model MODEL_ID` with
`--codex --allow-execution --plan-only`. The adapter starts a fresh ephemeral
read-only Codex session for each request. A trusted `--agent-command` JSON
argument array also requires `--allow-execution`. Include `--plan-only` to
limit either external adapter to planning. Custom adapters must implement
`agenda` and `judge` using the instructions in their requests, plus the
[remaining study and experiment roles](protocol.md#study-agent-interface).

### Specify a control before planning

Use `--design-note` for an additional protocol requirement, for example
`--design-note "Use three judges, five items and exactly five ratings per judge per item in both arms. Assert 75 ratings per trial. Change only presentation order."`
The text is recorded in `agenda/config.json` and sent with the design request.
The panel does not see that note. Include any constraint that affects question
selection in the topic too. The note is a request to the model. Independently
check whether the resulting code implements it. If a plan needs correction,
start a fresh run with the updated note. Resume preserves the accepted plan.

## Inspect and resume

For a `planned` run, check `study-report.html`, then inspect every file under
`experiments/*/input/`. Do the baseline, metric, controls, workloads and failure
criteria actually test the chosen question? Trace both arms on a single case.
Check the candidate signature, that the treatment actually reaches the scorer,
and that both arms receive the promised budget and matched random draws.
A changed plan needs a new run.

Planning rejects syntax errors and flags simple evaluators whose score fields
are all literals, a failure seen when a model copied example output. That check
can miss a constant stored in a variable or an invalid comparison. The chat
driver can reuse the same evaluator source for both splits. Verify that separate
seeds really do produce distinct evaluation data.

**Execution runs local Python with your account's permissions.** Search can
generate and execute additional candidates after planning. Use a dedicated,
isolated workspace with restricted network, filesystem and credential access.
Timeouts, a reduced evaluator environment and artifact hashes do not provide
isolation. External adapters may inherit credentials. Only run trusted code.

```console
agentic-research research --resume --directory ../plan --model MODEL_ID --allow-execution
agentic-research study-audit ../plan
```

Repeat the original driver settings, including any endpoint, credential variable
name, timeout, proxy option and output cap. Omit the original inputs, panel,
seed and study limits. A planned run reuses its accepted design and screening.
In a trusted environment, adding `--allow-execution` to the initial command
without `--plan-only` proceeds directly from planning to experiments.

## How the panel decides

1. The proposer returns three questions or abstains. Each question needs an exact
   quote from its first cited source, an affected decision, a gap, a proposed
   mechanism, a competing explanation, a low-cost test, the consequence of a
   negative result and resource requirements.
2. Three separate calls see cards with IDs and source IDs removed. After a seeded
   shuffle, each card appears once in each position. Judges rank all three,
   approve any subset, state an objection and suggest a test. By default the
   same backend handles all three calls. To vary models at one chat endpoint,
   repeat `--judge-model MODEL_ID` three times. Shared biases can persist.
3. A question needs two approvals and the lowest unique rank sum among eligible
   cards. A tie for first or no majority stops the study. Inspect
   `agenda/cards.json`, `agenda/judge-*-response.json` and `agenda/decision.json`.
   The panel compares the proposals supplied in this run. Its votes establish
   neither novelty nor a validated measure of scientific importance.

A literature or gap check can still halt an approved question. A `rejected` or
`revision_required` status is a deliberate stop. Review the rationale before
starting another study. A `blocked` status requires inspecting the reported
error and stage records. Use `agentic-research study-stop ../plan` to request
a stop between dispatches. Remove the resulting `STOP` file before resuming
settled work. Incomplete panels and uncertain calls are never silently replayed.

## Budget and evidence

| Setting | Default for a new model run | Scope |
| --- | ---: | --- |
| `--max-cycles` | 3 | Total proposed search cycles across experiments |
| `--max-evaluations` | 32 | Total evaluator invocations, including baseline and final tests |
| `--patience` | 0 | Stop a campaign after this many consecutive cycles without promotion. Zero disables it. |
| `--agent-timeout` | 120 s | External process timeout or chat socket timeout |
| `--max-output-tokens` | Unset | Sends `max_completion_tokens` per chat request when supplied |
| Evaluator timeout | 30 s maximum | Per evaluator invocation, possibly lower in the design |

With one chat request per role, a successful plan takes eight requests. These
cover one proposal, three ballots, literature, gap, hypothesis and design. A
full one-cycle study normally adds three experiment calls and one synthesis
call, for twelve total. The panel occupies one of the six study stages and
tracks its four calls separately. The chat CLI reports `usage` for the current invocation only. Compare
`reported_requests` with `requests` before relying on `prompt_tokens` and
`completion_tokens`. A provider may omit usage for some calls. The harness
has no global dollar limit.

When a chat model supplies just the cycle count for an experiment, the
driver reserves three role calls per cycle, enough search evaluations for
the baseline and each cycle, and two evaluations per final seed. Explicit
full budgets must pass the same workload checks.

Search records failed attempts and promotes only accepted, correct candidates
that improve the score. Selection freezes before final evaluation. If the
baseline remains the only selection, comparing it with itself cannot establish
a decisive result. Inspect the child reports, `evidence.json` and
`conclusion.json` alongside the rendered draft. A completed run can report a
negative or inconclusive answer. Review the interpretation yourself.

## Optional tools

| Influence | What can be used here |
| --- | --- |
| [ResearchStudio](https://github.com/microsoft/ResearchStudio) | Import a completed IdeaSpark proposal as context alongside your literature. |
| [Paper Idea Arena](https://github.com/muxuuu/paper-idea-arena) | Compare rotated cards internally or export one card with four supplied peers for separate Arena judging. |
| [P-Accept](https://github.com/mikutyan4/P-Accept) | Preview or explicitly launch a separate review of the draft. Review comments cannot reopen final evaluation. |
| [Factory AutoResearch](https://factory.com/news/autoresearch) | Use a bounded local baseline comparison, retain failed attempts and stop after repeated lack of improvement. No Factory service is called. |

See [handoff commands](handoffs.md) for required inputs and permissions.
These external tools are optional and scheduled separately by the operator.
