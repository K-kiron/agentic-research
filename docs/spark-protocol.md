# ResearchStudio-Idea generation in the taste experiment

This experiment asks whether a literature-grounded generation process improves
the quality of the options available to a selector. Both authors use the same
model, topic, objective, sources, and output format. Neither author sees the
four Arena reference cards, outcome labels, classifier results, or later
reviewer judgments. The benchmark must ensure the chosen sources and prompts
do not themselves disclose these inputs.

## Two comparisons

The controlled experiment asks each author to choose three distinct
interventions from a fixed menu and motivate them as research proposals.
Every proposal corresponds to one implementable protocol. The pilot can
measure the predictive performance of this intervention. A higher score
does not establish that it is new, important, or well explained.

In the open-ended comparison, `open_ended=True` removes all menu items from
the model input. Three route labels identify freely chosen methods through
review and revision. Use external blinded ratings to assess these proposals.
The fixed menu's numeric outcomes cannot be attributed to free proposals.

## What the author sees

The [Python implementation](../src/agentic_research/taste_spark.py) exposes
`generate_plain(packet, call)` and `generate_spark(packet, call)`. Both accept
a callback `call(tag, instruction, data)` returning a parsed JSON object. Each
call should use a fresh context. Retain the exact inputs and outputs for
reproducibility. Calls contain source text, proposals, and critiques.

The input contains a topic, domain, objective, and a list of sources with
unique string IDs, titles, and short summaries under `abstract`. The controlled
mode also needs at least three protocols with distinct string IDs and
descriptions. Each output card contains `problem`, `gap`, `insight`,
`mechanism`, and `why` in 80–115 English words total, plus `protocol_id` and
`source_ids` for the experiment controller. Exclude both ID fields from
blinded review. The code validates references against the supplied IDs.
It cannot prove the cited summary supports a claim.

## Authoring and review

The plain author writes three cards in a single request, `plain_generate`.
The ResearchStudio adaptation uses seven requests in the normal case.

| Stage | Retained work |
| --- | --- |
| `spark_map` | Classify each summary as core, adjacent, or off-topic. Tag up to three applicable patterns. Count each pattern at most once per relevant paper. |
| `spark_diagnose` | Find three bottlenecks, the decisions they affect, and alternatives to the preferred explanation. A packet with no relevant papers cannot advance. |
| `spark_select_draft` | Select a move and an optional child tactic for each proposed mechanism. Justify the choice, identify a naive alternative, and state a falsifying observation. |
| `spark_overlap` | Compare all three drafts with every supplied paper on framing, mechanism, insight, and domain. The program computes the most severe overlap for each draft. |
| `spark_audit` | A separate reviewer examines problem importance, method depth and feasibility, problem–method fit, and a competing baseline. Record targeted corrections. |
| `spark_revise` | Produce three equal-format cards while preserving the selected IDs. Bound claims and permit replication questions. |
| `spark_recheck` | Independently inspect the revised text for unsupported claims, protocol conflicts, unavailable inputs, or missing comparisons. Up to four targeted repairs are allowed, each with a fresh check. If a reviewer still objects, a fresh reader adjudicates the final prose against the packet without earlier drafts, critiques or source IDs on cards. One final protocol correction and independent check are possible. An unresolved objection stops the run. |

Both authors have at most eight additional response-format corrections
across an entire topic. Persistent length failures can also use up to five
copy edits per generator, with unchanged protocol and source assignments. This limit is separate from any network transport
policy. A correction receives the erroneous response and validation failure.
No post-selection scores can trigger regeneration. The two arms consume
different numbers of model calls. A difference estimates the effect of the
whole authoring process at those costs. It cannot isolate the effect of
pattern guidance alone.

## Reading a prior-art screen

Each four-character mask uses `1` for a match, `0` for a difference, and
`?` for unresolved evidence. The provisional level for a paper is five
minus the number of matches. Level 1 indicates overlap on all four axes.
Smaller values indicate more overlap. The closest paper has the minimum
level across the corpus. Ties favor a confirmed mechanism match, then the
more conservative lower bound. The program also computes the minimum
possible level if every unknown axis were a match. For example, `111?`
yields level 2 with a lower bound of 1. The audit sees both values.

This is a screen on the supplied summaries, before revision. No independent
full-paper novelty verdict is issued. A summary can omit a critical
assumption, and a proposed difference can have prior art outside the packet.
High overlap calls for narrower claims or explicit replication.

## Upstream provenance and limits

The adaptation is pinned to Microsoft ResearchStudio commit
[`2606133fa22155c4ee521fff14110c3c36ec9872`](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/ResearchStudio-Idea/README.md).
The [MIT license](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/LICENSE)
is included in the Python module.

- [IdeaSpark workflow](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/ResearchStudio-Idea/skills/idea_spark/SKILL.md) informs the
  separation of author, critic, revision, and implementability review.
- The [15 operational signatures](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/ResearchStudio-Idea/skills/idea_spark/references/ideation-patterns/overview.md)
  come from Git blob `9141ffaf1640abc45da1454cb8ace6865dd7788b`.
  The implementation also includes concise summaries of each of the
  [31 child tactics](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/ResearchStudio-Idea/skills/idea_spark/references/ideation-sub-patterns/overview.md).
  The parent map is pinned to Git blob `2029a8ab6a14f8aa8f2f308be397f7b8545de911`.
  Tactic IDs must belong to their declared parent. A tactic can be inapplicable.
- [Scoop-Check](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/ResearchStudio-Idea/skills/scoop_check/SKILL.md) supplies the four overlap
  axes and strongest-overlap rule. The uncertainty interval is a local extension.
- [Idea Quality](https://github.com/microsoft/ResearchStudio/blob/2606133fa22155c4ee521fff14110c3c36ec9872/ResearchStudio-Idea/evaluation/idea_quality/SKILL.md) informs three
  qualitative audit dimensions. These critiques do not determine the external
  outcome score.

The benchmark deliberately fixes a small corpus and batches three proposals
per stage. It does not launch the full upstream navigator, search additional
engines, inspect complete method sections, execute generated formulas, issue
official validation receipts, or reproduce the upstream benchmark scores.
The audit is model-based and separate invocations can share systematic bias.
Use the [IdeaSpark import](handoffs.md) for a separately completed upstream run.
