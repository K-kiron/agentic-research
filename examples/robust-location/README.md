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
