# Paper Idea Arena in the paired taste experiment

This adapter uses the real [Paper Idea Arena jury CLI](https://github.com/muxuuu/paper-idea-arena/blob/9966aab6e807ea8bd0dbd910f043c0338d4542bf/scripts/jury.py)
at commit `9966aab6e807ea8bd0dbd910f043c0338d4542bf`. The upstream project is
MIT-licensed. The adapter checks the script's SHA-256 after normalizing Windows
line endings and runs the verified copy in an isolated Python interpreter with
a reduced environment. The expected digest is
`e29b4b750cba5793bc8827c7ae9c07df67549f62fb37d0dce75a58b0f01d6ede`.

From a source checkout, exercise the integration offline with a scripted panel
after retrieving the upstream tool. No provider, credentials or GPU are needed
for this test.

```bash
git clone https://github.com/muxuuu/paper-idea-arena.git ../paper-idea-arena
git -C ../paper-idea-arena checkout --detach 9966aab6e807ea8bd0dbd910f043c0338d4542bf
PAPER_IDEA_ARENA_JURY=../paper-idea-arena/scripts/jury.py python -m pytest -q tests/test_taste_arena.py
```

## What is blinded

1. Confirm four distinct, comparable publications before generating proposals.
   Each peer needs a title, venue, year, official proof URL, source URL,
   comparison rationale in `match`, a pre-result summary in `abstract`, and
   either `verified_main: true` for conference papers or
   `verified_published: true` for journals. The caller is responsible for checking
   publication status. The jury validates the declared fields offline.
2. Give each proposal and each paper its own stateless card-making call. The
   drafter sees a de-identified source with the same neutral heading and task
   instructions. Proposal type, protocol ID, affiliation, outcome and source
   identifiers are excluded from the proposal inputs.
3. Shuffle the full pool and have a separate editor standardize descriptions of
   problem, gap, insight, mechanism and rationale. The editor supplies whole
   phrasings at two lengths. The adapter chooses intact phrasings near 400
   non-whitespace characters with a maximum length ratio of 1.15. A separate
   blind red-team pass can remove identity cues or asymmetric framing. Native
   validation checks disclosure, duplication, completeness and length again.
4. Build one deck per proposal in upstream `idea` mode with the strict role
   sequence. Each deck contains that proposal and the **same four edited peer
   cards**. Upstream `shared-check` enforces verbatim peer and scope identity.
5. Upstream `prepare` creates three fresh tickets per deck. Each item appears at
   three distinct positions. The upstream `prompt` command renders the private
   round's public A–E cards and shared computational research rubric. Each call
   receives just one round with no other rankings, identifiers, author history,
   experimental measurements or access to tools. This requires a stateless
   callback. Multiple calls to the same model can share biases.
6. Upstream `vote` checks and locks each response. A format repair must preserve
   any existing complete ordering. After all rounds lock, upstream `report`
   computes ranks, mean place, dispersion, Kendall's W, peer comparisons and
   possible identity recognition. Inspect warnings before drawing conclusions.

## Reading a result

The Python entry point is
`agentic_research.taste_arena.run_arena(candidates, peers, ask, directory, jury, seed=42, judge_model=..., judge_family=...)`.
Supply a trusted `ask(tag, instruction, data)` that returns one JSON object,
supports concurrent calls and omits its bookkeeping tag from the model input.
The paired experiment runs the full candidate pool once, then takes the best
proposal within each generator. Lower rank sums are preferred. Exact ties
are broken with a seeded shuffle. The adapter also preserves ties in the
upstream five-card place. Use the stored zero-based indices to map the
ranking back to the input list. The seeded shuffle does not control the
upstream cryptographically random round tickets or permutations.

The local directory contains private source mappings, drafts, moderation
records, shared-reference checks, locked round files, per-panel tallies and
`result.json`. Keep it private. A resumed study reuses accepted decks and
completed ballots for the same inputs and settings. A new run needs a clean
directory. With six proposals the normal path uses ten drafts, one pooled
edit, one symmetry check and eighteen single-round votes. Repairs can add
calls and must remain inside the outer budget.

## Interpretation and limits

The experiment adapts [upstream dispatch guidance](https://github.com/muxuuu/paper-idea-arena/blob/9966aab6e807ea8bd0dbd910f043c0338d4542bf/references/dispatch.md)
to short matched descriptions and compact English cards. It uses a fixed
publication set and short pre-result summaries instead of full-paper dossiers
or a fresh scout for each candidate. The anonymization and editing prompts
can miss identity cues or distort a mechanism. A single model family is
reported as such. There is no claim of independent human or cross-family
agreement. The optional evidence phase is excluded because pilot information
is a separate intervention in arm E.

Treat comparisons across decks as indirect and conditional on the chosen
peers. Agreement and rank relative to these peers do not measure downstream
scientific value. Use the independent outcome measures in the paired evaluation
to compare selectors. The lightweight `handoff arena` exporter remains available
for preparing a deck manually.
