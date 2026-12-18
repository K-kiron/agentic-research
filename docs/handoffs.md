# Optional tool handoffs

Each handoff is independent. The pipeline can run without installing any of these tools. Keep run files and review packets private and outside the checkout. Only use trusted scripts. External programs inherit your account permissions and environment. The default external process timeout is 1,800 seconds. Change it with `--timeout` if needed.

## Add an IdeaSpark proposal before planning

Complete the [ResearchStudio IdeaSpark flow](https://github.com/microsoft/ResearchStudio/blob/main/ResearchStudio-Idea/skills/idea_spark/SKILL.md) separately. Use the same Python environment as IdeaSpark. Point the importer at the completed run and a [dated brief](research-workflow.md) with actual literature. Set the access date to the date you obtained the proposal. It must fall within the brief's time boundary.

```bash
agentic-research handoff ideaspark \
  --script /path/to/ResearchStudio/ResearchStudio-Idea/skills/idea_spark/scripts/run.py \
  --run /path/to/ideaspark_run/topic --brief ../inputs/brief.json \
  --accessed 2026-12-18 --directory ../proposal --allow-execution
```

The importer calls the navigator's `next --dir` to check current receipts. It accepts only the successful current-version proposal step. IdeaSpark can also emit a DONE state for failed validation, which this bridge rejects. Unexpected navigator output stops the import.

Use `../proposal/brief.json` as the new pipeline input. The topic includes the dated proposal and the SHA-256 of the copied `phase4/idea.detail.en.md`. The proposal is context for the model. Literature sources keep their original files via absolute paths and must independently support any scientific claims. This adds the full proposal to the topic that models see, including any private details in the card. Share only material you have permission to send. Review the copied brief, downstream prompts and generated reports before using a remote service or sharing them.

## Compare an agenda card against four publications

Choose a card ID from the run's `agenda/cards.json`. Prepare `peers.json` as an array of four full reference objects in the [Arena schema](https://github.com/muxuuu/paper-idea-arena/blob/main/references/run.md). Verify each publication and comparability rationale yourself or use Arena's verification tooling. A true verification flag is your assertion. The exporter performs no web checks. Use `--venue-type journal` with journal references.

```bash
agentic-research handoff arena --cards ../run/agenda/cards.json --id RQ1 \
  --peers ../inputs/peers.json --out ../deck.json
python /path/to/paper-idea-arena/scripts/jury.py prepare ../deck.jury ../deck.json
```

The first command creates a private idea-mode deck. It projects question, gap, consequence, mechanism and importance onto Arena's problem, gap, insight, mechanism and why fields. Use `--insight "…"` to state the insight directly. Edit for comparable detail, tone and anonymity before running the second command. Ensure all five cards are within Arena's length tolerance. Reuse the same four references when comparing several alternatives.

For immediate preparation, append `--script /path/to/paper-idea-arena/scripts/jury.py --allow-execution` to the first command instead of running the second. Arena applies its own leak and balance checks. If preparation fails, inspect the saved deck and rerun the second command directly for diagnostics. The deck and packet directory must be new. Preparation does not run judges. Follow Arena's prompt and vote workflow externally. Only send the round-specific prompt to each judge. Keep the private deck, mappings and proposal history away from the judging workspace.

## Preview or launch a manuscript review

```bash
agentic-research handoff p-accept --draft ../run/manuscript.md \
  --venue ICLR --year 2027 --out ../review.md
```

The default command prints a JSON argument list. It makes no calls and needs no installed reviewer. Check the draft for private links and identifying material. [P-Accept](https://github.com/mikutyan4/P-Accept) can download peers and send manuscript content to a model, incurring charges. Install it separately on PATH and add `--allow-execution` only if authorized. Use `--model` to select a provider explicitly or P-Accept will use its own default.

The bridge accepts Markdown or PDF input and expects Markdown and JSON reports with matching stems. PDF rendering is optional. Existing report paths are protected. Inspect the actual comments and check for a page-limit rejection before interpreting a score. External reviews never update study conclusions or reopen the final evaluation.
