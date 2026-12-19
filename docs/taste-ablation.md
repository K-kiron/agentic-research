# Paired research taste experiment

The [first run](taste-results.md) asks which proposals get chosen, how blinded
models rate them, and whether the chosen interventions work on unseen data.
For your own topic use [ideate](ideate.md). For a no-API demo on archival data
use [taste-demo](taste-benchmark.md).

## Run

From a checkout, install the optional dependencies and obtain the exact
[upstream jury script](arena-protocol.md). Review the corpus and API prices in
[taste_budget.py](../src/agentic_research/taste_budget.py) before authorizing a run.
The script digest is checked locally. Models see publicly shareable research
content. Records and identity mappings stay in the output directory. Keep it private.

```bash
python -m pip install -e '.[taste]'
git clone https://github.com/muxuuu/paper-idea-arena.git ../paper-idea-arena
git -C ../paper-idea-arena checkout --detach 9966aab6e807ea8bd0dbd910f043c0338d4542bf
agentic-research taste-ablation --directory ../taste-trial \
  --jury ../paper-idea-arena/scripts/jury.py --allow-api --max-usd 8 --workers 8
```

Provide `OPENAI_API_KEY` through the environment. No dotenv files are loaded.
Use `--use-env-proxy` for a trusted HTTPS CONNECT proxy when necessary.
Add `--fixed-only` to omit open-ended generation. A paid run can issue over
900 API requests. The example caps this directory at eight US dollars at
configured rates. No invoice lookup or cross-directory accounting is performed.
The cap includes conservative reservations for concurrent work. Unreported
requests may consume the full reservation. A run can stop short of the limit.

Repeat the same command to resume. Input hashes, the cap and task order are
fixed in `design.json`. The ledger in `usage.jsonl` records reservations and
settlements. Count only the **last** entry per ID when totaling cost. Request and
response pairs live under `calls/`. Creating a file named `STOP` in the run
directory prevents new dispatches. Let pending calls finish. A crash leaving
unsettled reservations requires reconciliation before further paid work.

Once `choices.json` exists the rest is offline. To finish after interruption
or regenerate Markdown from the retained measurements, use the same checkout.

```bash
agentic-research taste-ablation --directory ../taste-trial --finish-only
```

The CLI checks the frozen design, input packets, proposal hashes, choices and
stage records. A new live run uses fresh model responses and jury tickets.
The offline path reuses cached machine learning measurements. To recompute
them independently, call `run_pilot` as described in the [pilot guide](taste-pilots.md).

## What varies

| Arm | Author | Selection |
| --- | --- | --- |
| A | Single author prompt | Direct ranking |
| B | ResearchStudio-Idea adaptation | Direct ranking |
| C | Same three proposals as A | Paper Idea Arena |
| D | Same three proposals as B | Paper Idea Arena |
| E | Same three proposals as B | Better pilot result among D's top two, ties keep D |

Each topic uses [four background summaries and four held-out peers](../src/agentic_research/fixtures/taste_corpus).
The authors use the same model, source packet, task and five-field card contract.
[IdeaSpark and Scoop-Check](spark-protocol.md) add explicit problem diagnosis,
pattern selection, a four-axis overlap screen, critique, revision and a fresh
review. The implementation works on a small supplied corpus. It does not
run a comprehensive literature search or the full ResearchStudio application.

The direct selector sees the topic and three anonymous original proposals.
[Arena](arena-protocol.md) compares each rewritten proposal against the same
four anonymized papers using three separate calls to the same model. It
ranks the pool by rank sum. These contrasts include the effects of rewriting,
context, comparative references and additional inference. They do not identify
the effect of one rubric, number of calls or specific prompt in isolation.

Two additional models score **all six original proposals** in a shuffled
order and its reverse. They see background and peer summaries without group
labels, selection decisions, agent histories or measurements. Importance,
novelty, non-obviousness, information value and feasibility are each scored
from 1 to 5 and weighted equally. The resulting blind mean is the primary
measure. All models come from one provider. Similar stylistic preferences,
inferred provenance and prior exposure to public papers remain possible.

## Separation and outputs

1. Generate three proposals per author per task. The 12 fixed tasks have six
   available interventions each. The six optional open tasks have no menu.
   Freeze direct and Arena choices plus ratings across all tasks in `choices.json`.
2. Run only D's first two interventions in the pilot on each fixed task.
   Freeze all E choices and the pilot hash in `nominations.json`.
3. Run all six registered interventions and the baseline on a disjoint pool.
   A percentile gives 20 points per alternative beaten and 10 per tie. Count
   strict wins over the task baseline separately. These outcomes test the
   registered intervention, not every explanatory claim in the card.
4. Inspect `summary.md`, `open_summary.md`, `stats.json`, `open_stats.json`
   and `rows.json`. The latter links choices to original proposals, blinded
   ratings, Arena ranks and per-seed pilot and final scores. Proposal indices
   are zero-based. No E or measured effect is imputed for open tasks.

Generation averages B−A and D−C. Selection averages C−A and D−B. The interaction
is (D−C) − (B−A). Pool compares the two sets before selection. The analysis
enumerates bootstrap resamples and sign flips by topic, keeping the paired
datasets together. Six topics and two reused datasets limit inference.
Intervals and unadjusted p-values are descriptive. Repeated ballots, splits
and proposals cannot be counted as independent replications.
