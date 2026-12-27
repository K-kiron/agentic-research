# From a topic to a ranked proposal

`ideate` generates three proposals for a computational research direction. It
uses the [ResearchStudio-Idea adaptation](spark-protocol.md) to map supplied
literature, diagnose gaps, compare mechanisms, challenge claims and revise
the proposals. The [Paper Idea Arena jury](arena-protocol.md) then compares
each proposal with the same four published peers across three blind ballots.
No fixed intervention menu or benchmark labels enter generation.

## Run on a public example

From the repository checkout, install the package and obtain the
[pinned upstream script](https://github.com/muxuuu/paper-idea-arena/blob/9966aab6e807ea8bd0dbd910f043c0338d4542bf/scripts/jury.py)
using the [Arena setup instructions](arena-protocol.md). Review the script
and the [example corpus](../src/agentic_research/fixtures/taste_corpus/label_noise.json).
The CLI checks the script digest before spending API tokens and runs the
verified copy with a reduced environment that excludes the OpenAI key.

Provide `OPENAI_API_KEY` through your process environment. The CLI ignores
dotenv files. This command sends topic and literature material to OpenAI
using `gpt-5.4-mini`. Use public or shareable materials. Keep the output
directory private because it includes full prompts, replies and blind identities.
Add `--use-env-proxy` only if you need a configured HTTPS proxy.

```bash
agentic-research ideate \
  --topic "When should we clean noisy labels if rare but valid cases matter? Use small public tabular datasets and one CPU day." \
  --corpus src/agentic_research/fixtures/taste_corpus/label_noise.json \
  --jury ../paper-idea-arena/scripts/jury.py \
  --directory ../ideas --allow-api --max-usd 1
```

The example sets a cumulative one-dollar limit for that directory. The
[meter](../src/agentic_research/taste_budget.py) reserves a conservative
amount before each call, settles on reported token counts at its configured
prices, and charges the reservation when usage is unknown. Check prices
before running. A reservation can stop the run before the limit is reached.
The provider invoice and work in other directories are separate.

## Bring your own corpus

Copy the example JSON and replace the two arrays. Use short, faithful
paraphrases and a paper-specific public URL for each record.

| Array | Required content |
| --- | --- |
| `sources` | At least one paper with `id`, `title`, `venue`, integer `year`, `url`, and a summary in `abstract`. Include strong competing explanations. |
| `peers` | Four different papers with the same fields, `proof` equal to the official paper URL, `match` explaining comparability, and exactly one publication flag. Use `verified_main: true` throughout for conference papers or `verified_published: true` throughout for journal papers. Optional `aliases` lists identifying names to remove. |

Verify the publications yourself. Use globally unique IDs such as `S1` and
`P1`. Repeated titles, summaries, IDs and URLs are rejected. Check for
alternate versions, aliases, result leaks and references to peers in your
topic or source summaries. Only generation papers reach the author. Peer
information enters later during preparation of anonymous comparisons.

## Inspect the result

- `winner.md` gives the selected original proposal, each route's ranks, and
  links to the cited summaries. The lowest rank sum wins, with seed 42
  breaking exact ties. A winner may still rank below all four peers.
- `input.json`, `calls/`, `proposals.json` and `usage.jsonl` preserve the
  inputs, model exchanges, three original proposals and cost ledger.
- `arena/result.json` and `arena/panel-*/` retain the comparison, agreement,
  recognition disclosures, individual ballots and reasons. Compare edited
  cards against original proposals for changes in meaning. All votes use
  the same model, so agreement can reflect shared biases.
- `brief.json` and `summaries/` contain only the winning idea's cited
  generation papers. The access date records when the local corpus was read.
  Exact matches to these files quote paraphrases. Consult the original papers
  before making any attribution or novelty claim.

To resume, repeat the command using the original topic, corpus and directory.
One process owns the directory at a time. A file named `STOP` there prevents
new dispatches. Remove it to continue after active requests settle. If a
reservation is unsettled, reconcile the ledger with provider usage before
authorizing more work. Retain all evidence. New runs can generate different
proposals, tickets and rankings.

## Continue to question screening

To take a PI-approved proposal directly into a Study, open the completed
directory with [`workspace --ideas`](workspace.md). The workspace keeps the
original proposals and Arena ranks, allows a different choice and asks for
separate approval before execution. For a new, independent screening round
using only the winner as context, follow the brief workflow below.

Check the imported brief locally without a model, using a fresh directory.

```bash
agentic-research study-init --brief ../ideas/brief.json --study-dir ../import-check
agentic-research study-audit ../import-check
```

To continue into [research planning](pipeline.md), replace `MODEL_ID` with
a model on your local chat endpoint and use another fresh directory.

```bash
agentic-research research --brief ../ideas/brief.json \
  --directory ../plan --model MODEL_ID --plan-only
```

The proposal supplies context. The research pipeline screens its own
questions and may choose a different question or stop for insufficient
evidence. The six-call Study allowance covers its research stages. Screening
and downstream model costs are separate from the `ideate` dollar cap.
Neither command above executes a generated experiment.
