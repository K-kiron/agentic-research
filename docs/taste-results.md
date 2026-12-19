# First paired taste trial

The [protocol](taste-ablation.md) was exercised on 18 tasks with 48 paper
summaries, 108 proposals and 324 locked Arena votes. The primary comparison
is the blind score of selected ideas. The secondary assessment measures the
predictive performance of a registered intervention. The study is exploratory.

## Selected proposals

| Arm | Author and selector | Blind, 12 fixed | Held-out percentile | Above baseline | Blind, 6 open |
| --- | --- | ---: | ---: | ---: | ---: |
| A | Plain, direct | 3.2000 | 46.7 | 5/12 | 3.7000 |
| B | Spark, direct | 3.2375 | 46.7 | 6/12 | 3.7667 |
| C | Plain, Arena | 3.2167 | 50.0 | 5/12 | 3.4667 |
| D | Spark, Arena | 3.2625 | 47.5 | 5/12 | 3.6833 |
| E | Spark, Arena, pilot | 3.2458 | 52.5 | 7/12 | — |

D minus A on the fixed tasks was +0.0625 on a five-point scale. The
paired 95% bootstrap interval by topic was [−0.108, +0.217] with seven
wins, one tie and four losses. E changed six of D's decisions. Relative to
A, E gained 5.8 percentile points [−20.8, +39.2]. The fixed tasks reuse
the same two classification datasets, three seeds and six topics. E receives
extra evidence. Neither result establishes a general improvement.

| Paired blind change | Fixed | Open |
| --- | ---: | ---: |
| Spark across both selectors | +0.042 | +0.142 |
| Arena across both authors | +0.021 | −0.158 |
| Interaction | +0.008 | +0.150 |
| All Spark proposals versus all plain proposals | −0.013 | +0.189 |
| D minus A | +0.063 | −0.017 |

For open topics, Spark's pool gain had an interval of [−0.022, +0.386].
D minus A had an interval of [−0.292, +0.242]. The open D proposals
scored higher for feasibility (+0.333) and information value (+0.333).
Importance (−0.167), novelty (−0.375) and non-obviousness (−0.208) declined.
The two reviewer models disagreed about the direction of B minus A. No
human preferences or outcomes for these open proposals were observed.

## Checks and changes during the trial

- Generation and selection used gpt-5.4-mini. Two other OpenAI models
  (gpt-4.1 and gpt-5.4) provided 72 blind reviews including order reversals.
  The main run used 927 API requests, including format errors, revised
  authoring and two unsuccessful replies with token counts. This was a
  development run. The controller was hardened before all choices froze.
  Recovery reused completed stages, corrected tactic notation and word counts,
  and added bounded reviews of drafts that conflicted with the protocol.
  All 18 tasks remained in the analysis.
- The outputs froze before pilots. The SHA-256 of the canonical selection
  list was `4f1675e8430d4f4cd7d7ff3514a18d4af76f6a181777b73578af7591a458b7d6`.
  Scores used NumPy 2.3.5 and scikit-learn 1.9.1.
- Two open tasks carried internal route numbers in six original cards.
  The Arena voting decks had no such tokens. After removing the numbers and
  rerunning the affected direct rankings and external ratings, A and D both
  scored 3.7083, B 3.7917 and C 3.5083. D minus A was 0.000 [−0.267, +0.242].
  Omitting both topics instead gave +0.200 on four tasks. These are post hoc
  checks. The primary measurements above remain unchanged.
- In 17 edited pools, length balancing after the red-team pass switched
  88 of 900 fields to another editor phrasing. A separate retrospective
  model check of all final cards flagged one possible method cue
  (temperature scaling). Two of 324 ballots reported possible recognition.
  The current code removes route markers before comparison and rechecks
  alternate phrasings before voting. A fresh run may differ.
- Measured payoffs follow the registered protocol. For example, a plain
  imbalance proposal specified bootstrapping minority examples while the
  registered implementation retains all minority rows. A Spark isotonic
  proposal described probabilities where the implementation uses logits.
  Some claims thus extend beyond the exact implementation. Performance does
  not validate the whole proposal.
- Three ballots per deck share a model. Four of 36 within-pool first places
  tied on rank sum and used the declared seeded tie break. The benchmark
  compares complete workflows with different compute costs. It cannot isolate
  prompt wording, model familiarity or the value of additional inference.

The strongest case for using Spark here is developing several testable
alternatives. Keep the original candidates visible. A panel's choice or a
short pilot alone cannot establish which question matters most.
