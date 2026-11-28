# Research basis and scope

Agentic Research explores a general loop: state a hypothesis, implement an experiment,
collect evidence, review the result, and decide what to try next. It is a local
experimental harness, with explicit task contracts and a retained evidence trail.
Its first milestone is a reproducible offline demonstration of orchestration.

## Paper context

[The Agentic Scientist: Orchestrating Coding Agents for Automated Scientific
(Co-)Discovery](https://arxiv.org/html/2610.18933v1) describes contract-driven research
cycles, distributed experimentation, retrospective controls, and evidence-grounded
reporting. Its evaluations concern computational machine learning. Manuscript scores
mostly use automated reviewers; the externally reviewed Error Diffusion paper involved
human direction, verification, and editing. The authors identify incomplete task
drafting and evaluator/rubric gaps as limitations. These results motivate an
orchestration design; they do not establish general scientific correctness, novelty,
or transfer to physical experiments and human-subject studies.

## Official source reference

The paper links to [SakanaAI/AI-Scientist-v3](https://github.com/SakanaAI/AI-Scientist-v3).
The source inspection informing this design used commit
[`f8ae47d324edcb6c0d430552f1c7729748c0d411`](https://github.com/SakanaAI/AI-Scientist-v3/tree/f8ae47d324edcb6c0d430552f1c7729748c0d411).
Its [license](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/LICENSE)
is Apache-2.0; its [package metadata](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/pyproject.toml)
labels the release Alpha. This repository implements its own smaller design and does
not copy upstream implementation code. Future copied material requires a separate
license and notice review.

| Inspected upstream mechanism | Translation in this project |
| --- | --- |
| [Structured hypothesis and rubric bundles](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/src/orchestrator/idea_bundle.py) | Each idea declares a hypothesis, falsification condition, plan, and target rubric IDs. |
| [Separate rubric completion and score promotion](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/src/investigation/campaign_loop.py#L550-L609) | Contract completion and candidate promotion remain separate recorded decisions; this project additionally requires review acceptance for promotion. |
| [Evaluator-authored, validated evidence](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/src/investigation/evaluation_evidence.py) | Per-seed result files, finite metrics, and hashes ground summaries. Agent statements are not evaluation results. |
| [Search-only task context](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/src/investigation/public_task_contract.py) | Driver requests omit final evaluator details, final seeds, and final results. |
| [Frozen final evaluation](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/src/final_evaluation/runner.py) | Selection seals before final evaluation and cannot feed another search cycle. |
| [Audit inputs bound to hashes](https://github.com/SakanaAI/AI-Scientist-v3/blob/f8ae47d324edcb6c0d430552f1c7729748c0d411/src/orchestrator/paper_evidence_audit.py#L1819-L1874) | Candidate/evaluator identity is checked around execution and before selection. A hash establishes identity, not scientific validity. |

These are source-level observations, not a reproduction of upstream experiments.
Upstream availability, test files, and documentation do not prove runtime behavior
in this project's environment.

## Evidence consistency

A [2026 PNAS study](https://pmc.ncbi.nlm.nih.gov/articles/PMC13663820/) found that
execution traces improved detection of methodological pitfalls in its controlled
audit dataset. The [Into the Unknown preprint](https://arxiv.org/abs/2610.19159)
also documents discrepancies between reported numbers and recorded evidence.
[Inspect](https://inspect.aisi.org.uk/eval-logs.html#recomputing-metrics) supports
recomputing aggregate metrics from per-sample scores. Campaign audit applies that
principle to retained per-seed evaluator outputs and verifies the aggregates before
they appear in reports or enter Study evidence. The check establishes consistency
within the configured evaluation.

## Local engineering influence

[DutyLoop](https://github.com/K-kiron/dutyloop/tree/b42d235a78b983cc41eeea0e8db644d597cff55e)
supplies a complementary engineering principle: bind acceptance to the
actual artifact being accepted, and make phase handoffs explicit. Here, a measured
candidate is associated with its source hash and result files; later edits must not
inherit an earlier acceptance decision. Agentic Research is a separate repository
and does not depend on or modify DutyLoop.

## What the first milestone can establish

The offline example compares location estimators on fixed synthetic contaminated
samples. Its driver uses scripted choices. A successful demonstration can establish
that contracts, budgets, evaluation, review, selection, and reporting work together
for that fixture. It cannot establish research-agent quality or scientific novelty.

A higher mean score establishes only the declared comparison on the declared seeds.
Review acceptance is a recorded judgment, not independent replication. A passing
rubric establishes only what the rubric and evaluator actually check. Missing data,
execution failures, rejected candidates, and negative findings must stay visible.

Evidence still needed for broader claims includes live-driver trials with measured
costs, independently checked task/evaluator quality, baseline and ablation studies,
replication across seeds and tasks, and domain-expert assessment of resulting claims.
Parallel discovery, literature-to-code baselines, manuscript generation, and physical
or human-subject experimentation are outside the first-version scope.
