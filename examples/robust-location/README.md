# Robust location example

Run the bundled task without model credentials:

```console
agentic-research demo --directory ../research-demo
```

The source of this example lives in `src/agentic_research/fixtures/` so the same
fixture is available in source checkouts and installed wheels. The command copies
it into the requested new directory before creating a campaign.

The evaluator generates contaminated Gaussian samples from a fixed seed. Search
uses seeds 11 and 22. Final evaluation uses 101 and 202 with a prespecified range
of outlier sizes. The score is negative mean absolute location error (larger is
better). This is a small numerical demonstration with no external dataset.

The scripted driver deliberately returns an invalid estimate in its first cycle,
then a median estimator, then the arithmetic-mean control. These fixed decisions
exercise failure retention, improvement selection and a negative comparison.
They do not test model creativity, research autonomy, or hypothesis discovery.

## Full study demonstration

```console
agentic-research study-demo --directory ../study-demo
```

This separate command wraps local numerical experiments in the complete Study
workflow. Scripted research responses select a question, review explicitly synthetic
source notes, record a gap, propose contributions and hypotheses, design experiments,
then synthesize retained final observations. The child experiments execute actual
local evaluator subprocesses. The fixture tests orchestration and traceability; it
does not search the literature or establish novelty or research quality.

Open `../study-demo/study-report.html` and inspect `conclusion.json`. The study report
links to child experiment reports and final result files when present. Source metadata
and the as-of boundary describe the supplied fixture corpus, not independently
verified publication history. See the [study workflow guide](../../docs/research-workflow.md)
to provide your own brief and adapter.
