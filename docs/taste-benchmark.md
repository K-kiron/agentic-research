# Choosing an experiment with rTaste

If you can pursue just one of five proposals, which signal should guide that choice?
Try two objectives on the same 415 registered experiments.

```console
agentic-research taste-demo --directory ../taste-novelty
agentic-research taste-demo --directory ../taste-event --objective event
agentic-research study-audit ../taste-novelty
```

Use a new directory each time. Open `study-report.html` in each directory for the
question, trial design, six final observations and verdict. The child report in
`experiments/selection/run/report.html` shows the development search, including
the candidates that lost. These commands run bundled Python code offline. There
are no model requests or GPU requirements.

## What changes when the objective changes?

The default run selects the highest event forecast on four development papers.
On three other papers the frozen selector does better at predicting a registered
event than it does at finding non-obvious experiments. The two questions lead
to different decisions about whether to adopt that selector.

| Objective | Selected policy | Final mean | Uniform baseline | Difference |
| --- | --- | ---: | ---: | ---: |
| `good_bno` (default) | Highest event forecast | 8.59% | 11.36% | −2.78 pp |
| `event` | Highest event forecast | 68.43% | 45.40% | +23.03 pp |
| `good` | Highest event forecast | 56.82% | 50.71% | +6.11 pp |
| `informative` | Highest event forecast | 64.90% | 50.30% | +14.60 pp |
| `auditors_first` | Lowest mean rank across six judges | 27.27% | 20.00% | +7.27 pp |

Differences use unrounded estimates. This small retrospective split illustrates
sensitivity to the choice of outcome. It provides no evidence of general superiority.
The successful execution of a study and support for its hypothesis are separate
outcomes. Look for `not_supported` in the default run's `conclusion.json`.

| Value of `--objective` | What earns credit |
| --- | --- |
| `good_bno` | The `good` label and at least two reviewers each judged the experiment beyond the paper and non-obvious. |
| `good` | The upstream assessment found the completed experiment sound, valuable and new. |
| `event` | The experiment met its registered threshold. All three undelivered experiments receive zero credit. |
| `informative` | The experiment was sound and the evidence was judged informative, including contrary or mixed evidence. |
| `auditors_first` | Top mean research-value rank from the post-execution auditors, with credit split on ties. |

Each evaluator also records `informative_miss`, the share of picks yielding sound,
informative evidence while missing their registered event. This is a joint rate over
all picks. A missed threshold can still inform the next experiment.

## How selection works

1. A fixed driver supplies the Study roles and four candidate implementations.
   The Campaign runs one Python evaluator per policy and paper. It replays
   choices on archived outcomes, without rerunning the underlying ML experiments.
2. The seven papers are sorted by arXiv ID. The first four define development
   (48 groups), the last three define the final comparison (35 groups). Integer
   seeds in the reports are arXiv IDs with the decimal point removed. Each
   evaluator embeds only its own split.
3. For each group of five, compare uniform choice (policy 0) with the first proposal
   (1), proposer rank (2), mean of six judges' ranks (3) and highest forecast of
   the registered event (4). Selectors see only proposal order, proposer rank,
   event forecast and the sum of the six judge ranks. Labels enter the scorer.
   Mean judge rank is a simple aggregation of archived rankings. No live judges
   are invoked.
4. Average tied choices exactly, then average groups within each paper, then give
   each paper the same weight. A strict development improvement promotes a
   candidate. The incumbent wins ties, so uniform choice can also survive.
5. Seal selection before the final evaluation. Compare the selected policy to
   uniform choice on the same three papers. Invalid or missing final evidence
   gives an inconclusive answer. Every final record is linked in `evidence.json`.

The included data was public before this split was defined. Access separation in
the protocol does not prevent a user from reading the final rows. Judgments come
from models, groups share sources, and compute cost varies by experiment. This
exercise tests selection given a set of proposals. General research taste, the
importance of new scientific questions and real-world cost efficiency would need
fresh experiments and independent evaluation.

## Attribution and reproduction

Art Kanke, [rTaste: Do Research Agents Have Taste? Evaluating Early Stage Research
Judgment](https://arxiv.org/abs/2610.40488) (2026). The derived data in
[`taste-data.txt`](../src/agentic_research/fixtures/taste-data.txt) and copies
embedded in the generated evaluators are available under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep this attribution
when redistributing the data. This is a separate analysis.

[Original CSV and field definitions](https://github.com/ArtKanke/rTaste/tree/641f2c6d23ce50da59f57e1bb36220cc98d38146/data).
The original `mves.csv` has SHA-256
`fb6ab26a512447b35b708aac6aa6662fb02ca1874177d734a134f39f9478e386`.
The projection preserves row order. It renames seed, mve, agent_rank and
agent_probability to paper, slot, rank and forecast. It keeps condition and
auditors_first, stores the six judge ranks as a sum and encodes event and good
as 0/1. Blank events count as zero. The derived columns are
`good_bno = good AND bno_2of3` and `informative = sound AND informative_2of3`.
All other fields are omitted.
