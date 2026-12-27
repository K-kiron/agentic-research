# Configuring a research team

## First run

Install the package as described in the [workspace guide](workspace.md).
The following command starts a fresh offline project with no network
requests or model fees.

```bash
agentic-research workspace --demo --team --directory ../team-study
```

Open the private loopback URL printed in the terminal. Select **研究团队** or
a group at the station. The four station positions lead to the actual members
in each group. The initial roster has 12 members. Each has a stable ID,
display name, portrait, model profile, research lens, written strategy and
cumulative spending limit. The editor also shows group ceilings and usage.

1. Select an author. Change the model profile and lens, inspect the guidance
   and set a personal ceiling. Use **增员** or **移出** to change group size.
2. **保存团队** persists the configuration without dispatching work. Reopen
   it, inspect the previous version and then select **启动研究**. A stale
   editor cannot overwrite a different tab's decision.
3. Watch the station, event journal and member ledger. Open **PI 收件箱**
   after the panel finishes. Compare original drafts in **候选池** and check
   which reviewers disagree on feasibility, novelty or rigor.
4. Select any reviewed question, including one supported by a minority.
   **补读材料** revisits the local sources without replacing the votes.
   **重新组队** archives the round and reopens the editor. A new launch
   repeats reading and proposal work within the same project budget.
5. Review the experimental design and approve execution separately. Inspect
   final measurements, the study report and the working draft. Audit the
   saved evidence or resume a settled project with the following commands.

```bash
agentic-research study-audit ../team-study/study
agentic-research workspace --resume --directory ../team-study
```

A demo uses scripted profiles with different simulated rates. The lens
selects from the three archived rTaste objectives. Profiles also vary
proposal commentary and review scores. Each candidate's wording determines
its evaluator objective, even after merging duplicates or reordering the
team. The local Python evaluator runs on archived data. Free-text strategies
are saved for inspection. Only a model run interprets them. Demo question
edits remain notes because the archive cannot test arbitrary questions.

## Model runs

Use the [routing JSON format](workspace.md#model-routes) to declare trusted
providers, model IDs, prices, token limits and credential variable names.
Only model aliases, provider names and model IDs are sent to the picker.
A member can use any declared profile. Check the data policy of each
provider before authorizing dispatch. Keep credentials out of all roster
fields, free text and source material.

```bash
agentic-research workspace --brief ../brief.json --models ../routes.json --team --max-usd 25 --holdback-usd 3 --directory ../lab
```

A new team also accepts `--topic` with `--arxiv-query`. This performs the
initial retrieval before team setup. The separate `--ideas` import keeps
its original jury and cannot be combined with a new team. The setup screen
waits for the PI before sending any model requests. Each dispatched request
uses only its assigned member's selected profile and research strategy.
The operator's role settings and three judge profiles seed the original
roster. Each member's selection then takes precedence. Unselected profiles
do not require credentials for the team run.

To execute a model-generated design, review all program inputs and use
a trusted isolated environment. The local runner has your account's
privileges. Stop the server at the design gate and run the following
command. It preserves the existing roster, ledger and evidence. The
browser still requires a separate PI approval.

```bash
agentic-research workspace --resume --directory ../lab --models ../routes.json --allow-execution
```

## How a round works

| Group | Members | Assignment |
| --- | ---: | --- |
| Reader | 1–3 | Each checks the supplied corpus independently. The first reader handles targeted follow-up. |
| Author | 2–6 | Each receives the same source snapshot and one reading in round-robin order. Each proposes one research question without seeing peer drafts. |
| Judge | 3–5 | Each receives a separately rotated packet without structured author IDs, source IDs, model names or previous votes. Judges also rotate for experimental cycle reviews. |
| Designer | 1 | Checks the gap, develops a hypothesis and prepares the controlled experiment. |
| Experimenter | 1 | Proposes and implements search candidates. Evaluation remains a separate Python process. |
| Writer | 1 | Synthesizes the sealed evidence before the deterministic draft renderer runs. |

A single worker dispatches the independent requests sequentially. Roles
have separate instructions and budgets. No long-lived chat transcript is
shared. Authors see the same corpus. A separate strategy or model does not
establish independent scientific judgment. Free text can still identify
an author.

The pool retains every proposal. Only matching normalized question,
mechanism **and** test text share a review slot. This conservative rule
handles typography and light wording changes. It does not infer semantic
equivalence. A PI revision in a model project starts a new blinded vote on
the updated wording and preserves original drafts and prior ballots.

Reviewers rank all anonymous labels, choose which to fund, record an
objection and a proposed check, and score each dimension from 1 to 5.
A recommendation requires a strict majority willing to fund a candidate
and a unique lowest rank sum among those candidates. Split votes, first
and last place disagreement, rating spreads of at least three points and
tied leaders are flagged. Candidates with nonzero support below half the
panel remain available. The PI decides even if there is a recommendation.

## Configuration and accounting

Use **导出配置** to save the displayed roster as `research-team.json`.
It contains `members` and `limits` only. Reuse it with a new project.

```bash
agentic-research workspace --demo --team ../research-team.json --directory ../second-team
```

For model runs, map the member profile aliases to declared entries in
`--models`. Simulated aliases belong to the demo. Each exported member has
the following shape.

```json
{
  "id": "author-a",
  "name": "Mira",
  "role": "author",
  "profile": "planner",
  "lens": "contrarian",
  "strategy": "Seek an alternate mechanism and specify what observation would rule it out.",
  "limit": 2500000,
  "avatar": 0
}
```

IDs start with a lowercase letter and allow up to 32 lowercase letters,
digits, underscores or hyphens. An ID stays in its original group. Portraits
are numbered 0 through 3. Lenses are `novelty`, `rigor`, `feasibility`,
`contrarian`, `transfer` and `evidence`. Each group key in the table
(lowercase) needs an entry in `limits`. The UI uses dollars. JSON limits
use positive integer micro-USD, so 2500000 means USD 2.50.

The project, role, group and member limits are checked together when
reserving each attempt. Group ceilings share the project allowance and
are not additional funding. Reconfiguration does not refund earlier
work. A removed member's charges stay in the group total. A project cap
increase leaves individual and group ceilings unchanged. If a member or
group limit stops an early panel, inspect the ledger and adjust the team
before starting another round. After selection a hard cap can block the
study. Leave room for planning, experiments and synthesis. Uncertain
dispatches are never silently retried.

Inspect `study/review/vN/` for each round's frozen team, readings, original
requests and responses, pool and ballots. The selected round also records
`study/agenda/team.json`, `pool.json`, `ballots.json` and `pi-history.json`.
The team version changes with configuration edits. The review round changes
with a new exploration or a revised question. Keep all project data private.

The [browser regression check](workspace.md#browser-regression-check)
accepts a fresh default team demo and verifies configuration export, a
save and reload, member charges, the candidate pool and the complete study.
