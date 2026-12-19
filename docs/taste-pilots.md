# Research taste pilots

## What counts as a successful prediction?

Given a specified classification problem, a proposal must identify one of six
predefined interventions and explain a testable reason for using it. An evaluator
runs that intervention against the same baseline on unseen rows. The resulting
metric answers a narrow question about experimental payoff under the specified
conditions. Importance, originality, negative findings and scientific judgment
need their own evaluation. Two proposals mapped to the same intervention obtain
the same measured payoff, even if one explains a much better research question.

The available interventions are public and frozen in
[`taste_pilot.py`](../src/agentic_research/taste_pilot.py). The runner never
executes text written by a model. It uses NumPy, SciPy, scikit-learn and
threadpoolctl. The loaders use data bundled with scikit-learn, with no download
or separate model calls during scoring.

## Data and separation

- [Wisconsin Diagnostic Breast Cancer](https://archive.ics.uci.edu/dataset/17/breast+cancer+wisconsin+diagnostic).
  The scikit-learn copy has 569 observations and 30 numeric features. Here the
  positive class is malignant. This is a retrospective algorithm exercise with no
  clinical validation.
- [Optical Recognition of Handwritten Digits](https://archive.ics.uci.edu/dataset/80/optical+recognition+of+handwritten+digits).
  The scikit-learn copy contains 1,797 eight-by-eight images from the UCI test
  subset. We use a binary partition of digits 5–9 versus 0–4, with pixels as
  features. The digit groups are an experimental convention.

Each dataset is divided by a stratified random split with seed 3029. Pilot and
final have entirely disjoint row pools, including training rows. Within a pool,
seeds 147, 523 and 829 define three stratified 70/30 train/test splits. The
baseline and alternatives share the same split and any corruption. Noisy
labels, missing cells and random features are constructed with a seed offset
of 10,000 in the pilot and 20,000 in the final pool. The scorer averages the
three metrics with equal weight and retains individual scores. The three
splits overlap, so they are repeated measurements, not independent datasets.

Freeze every A–D selection before examining pilot results. For an E decision
between two proposals, call the pilot on just the two corresponding protocol
IDs from D. Freeze all E choices before looking at final outcomes. Once frozen,
the final evaluator can score every option to measure regret against the best
available intervention. The low-level scorer itself does not enforce a lock,
and a second analysis of the same public final data is exploratory.

## Scoring and controls

Balanced accuracy is the mean of sensitivity and specificity. Calibration
uses one minus the mean squared error of the probability for the positive class,
so larger scores are always better. Compare methods on the same case first.
Keep calibration and balanced accuracy separate when interpreting raw
differences. Rankings and top-choice counts can be summarized across cases,
with explicit handling of ties.

The common model is L2 logistic regression on features standardized using
training statistics. When cross-fitted predictions are needed, scaling and
logistic fitting both occur inside each of four stratified training folds.
The registry lists exact intervention identifiers and their descriptions.

| Domain | Common comparison | What changes |
| --- | --- | --- |
| Label noise | Flip a random 25% of training labels, keeping the test labels clean. Fit ordinary logistic regression. | Local relabeling or weighting, cross-fitted filtering or soft labels, nearest centroid, or a shallow forest. |
| Class imbalance | Downsample positive training rows to approximately one per nine negatives. Test on natural prevalence. | Class weighting, oversampling, neighbor interpolation, balanced bagging, prior threshold or threshold chosen from cross-fitted predictions. |
| Calibration | Use the logistic model's predicted probabilities. | Logistic, isotonic, temperature or beta recalibration, bootstrap prediction averaging, or shrinkage toward the training prior. |
| Missing values | Mask cells independently with probability 0.35 before scaling, in training and test. Impute training medians. | Mean imputation, indicator features, nearest neighbors, random marginal draws, low-rank reconstruction, or native missing-value routing. |
| Feature selection | Append three Gaussian nuisance columns per original feature and shuffle columns. Rank by binary ANOVA F score, implemented via absolute correlation. | Keep ten columns using mutual information, sparse regression, trees, bootstrap stability, redundancy penalties or recursive elimination. |
| Active learning | Start with 16 randomly labeled rows and acquire eight more per round for three rounds, uniformly at random. | Uncertainty, coverage, boundary coverage, committee variance, clustering or density weighting. The same unlabeled feature pool is available to every policy. |

The active-learning baseline and alternatives share their initial labels.
The acquisition rule uses only acquired labels and the pool's feature vectors.
If the initial labels belong to one class, acquisition falls back to random
sampling until both classes appear. Test rows never enter acquisition.

## Reproduction

Inspect the available cases before soliciting predictions. To check a selected
pair after the ranking has been recorded, run the following Python in the
installed environment.

```python
from agentic_research.taste_pilot import cases, run_pilot

case = next(item for item in cases() if item["id"] == "label_noise_digits")
# Example identifiers only. In an ablation use the actual two shortlisted IDs.
shortlist = ["local_vote", "conflict_filter"]
pilot = run_pilot(case, "pilot", protocol_ids=shortlist)
print(pilot["scores"])
```

After all decisions are fixed, use `run_pilot(case, "final")` to obtain all
six effects against the baseline. For each proposal subtract `baseline` from
the corresponding entry in `scores`. The result includes `per_seed` records.
Record package versions with results. The implementation limits numerical
thread pools to one worker. Run independent cases serially or in separate
processes because numerical thread limits are process-wide.

## Limits

These are six design problems on two reused datasets. The twelve blocks
share observations and are correlated. Artificial corruption and the binary
digit partition limit generalization. A selected intervention's compute cost
can differ from that of another intervention, although the data split,
corruption and labeling budget are controlled. Good results on these tasks
alone cannot validate open-ended ideation, model creativity or publication
prospects. A selection method with a pilot also uses extra experimental
evidence, so its advantage should be reported alongside its incremental cost.
