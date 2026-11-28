"""Render evaluator observations with direct evidence links, never invented claims."""

from __future__ import annotations

import html
import json
from pathlib import Path
from urllib.parse import quote


def _text(value):
    return html.escape(str(value))


def _score(value):
    return "unavailable" if value is None else f"{value:.6g}"


def _evidence(summary):
    rows = []
    for record in (summary or {}).get("evaluations", []):
        path = record.get("result", "")
        if not path or Path(path).is_absolute() or ".." in Path(path).parts:
            continue
        rows.append(
            f'<li>Seed {_text(record["seed"])}: '
            f'<a href="{quote(path, safe="/")}">result JSON</a> '
            f'<code>{_text(record.get("result_sha256", ""))}</code></li>'
        )
    return "<ul>" + "".join(rows) + "</ul>" if rows else "<p>No completed evaluation evidence.</p>"


def render_report(campaign) -> Path:
    state = campaign.status()
    audit = campaign.audit(state=state)
    if not audit["ok"]:
        raise ValueError("Cannot report changed evidence: " + "; ".join(audit["errors"]))
    run_dir = campaign.run_dir
    baseline = (state.get("baseline") or {}).get("search") or {}
    rows = []
    details = []
    for cycle in state["cycles"]:
        search = cycle.get("search") or {}
        idea = cycle.get("idea") or {}
        review = cycle.get("review") or {}
        rows.append(
            f'<tr><td>{_text(cycle["id"])}</td><td>{_text(idea.get("title", "Interrupted proposal"))}</td>'
            f'<td>{_text(cycle["status"])}</td><td>{_score(search.get("score"))}</td>'
            f'<td>{_text(search.get("correct", "unknown"))}</td>'
            f'<td>{_text(cycle.get("contract_complete", False))}</td>'
            f'<td>{_text(cycle.get("promoted", False))}</td></tr>'
        )
        details.append(
            f'<details><summary>Cycle {_text(cycle["id"])} · {_text(idea.get("title", "No validated idea"))}</summary>'
            f'<p><b>Hypothesis:</b> {_text(idea.get("hypothesis", "unavailable"))}</p>'
            f'<p><b>Falsification:</b> {_text(idea.get("falsification", "unavailable"))}</p>'
            f'<p><b>Review:</b> {_text(review.get("rationale", "No completed review"))}</p>'
            f'<p><b>Failure:</b> {_text(cycle.get("error", "none recorded"))}</p>'
            f'<p><b>Candidate SHA-256:</b> <code>{_text(cycle.get("sha256", "unavailable"))}</code></p>'
            + _evidence(search) + '</details>'
        )
    final = state.get("final") or {}
    final_baseline = final.get("baseline") or {}
    final_selected = final.get("selected") or {}
    artifact_rows = []
    for path, digest in sorted(state.get("artifacts", {}).items()):
        if path.startswith("evaluations/"):
            artifact_rows.append(
                f'<li><a href="{quote(path, safe="/")}">{_text(path)}</a> <code>{_text(digest)}</code></li>'
            )
    claims = []
    for label, summary in [("search_baseline", baseline), ("final_baseline", final_baseline),
                           ("final_selected", final_selected)]:
        if "score" in summary:
            claims.append({
                "id": label, "observation": "mean evaluator score over recorded seeds",
                "value": summary["score"], "correct": summary["correct"],
                "evidence": [{"path": r["result"], "sha256": r["result_sha256"]}
                             for r in summary["evaluations"]],
            })
    report = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(state['name'])} — Research evidence</title>
<style>
:root{{color-scheme:light;--ink:#172e30;--muted:#536968;--line:#ccd8d3;--accent:#086f65}}
*{{box-sizing:border-box}}body{{margin:0;background:#f4f4ee;color:var(--ink);font:16px/1.6 system-ui,sans-serif}}
main{{max-width:1120px;margin:auto;padding:48px 28px}}header{{border-top:6px solid var(--accent);padding-top:24px}}
h1{{font-size:clamp(30px,5vw,48px);line-height:1.15;margin:12px 0}}h2{{font-size:24px;margin-top:36px}}
.eyebrow{{letter-spacing:.13em;font-size:12px;text-transform:uppercase;color:var(--accent);font-weight:700}}
.subtle{{color:var(--muted)}}.stats{{display:flex;flex-wrap:wrap;gap:28px;margin:28px 0;padding:20px 0;border-block:1px solid var(--line)}}
.stats strong{{display:block;font-size:24px}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}
th,td{{padding:12px 10px;border-bottom:1px solid var(--line);vertical-align:top}}th{{font-size:12px;text-transform:uppercase}}
a{{color:var(--accent)}}code{{font-size:12px;overflow-wrap:anywhere}}details{{padding:16px 0;border-bottom:1px solid var(--line)}}
summary{{cursor:pointer;font-weight:650}}.note{{background:#e3ece5;padding:18px 22px;border-left:3px solid var(--accent)}}
footer{{margin-top:40px;font-size:13px;color:var(--muted)}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
</style></head><body><main>
<header><span class="eyebrow">Agentic Research / evidence record</span><h1>{_text(state['name'])}</h1>
<p>{_text(state['question'])}</p><p class="subtle">Driver: {_text(state.get('driver') or 'not started')}</p></header>
<div class="stats"><div>Status<strong>{_text(state['status'])}</strong></div>
<div>Search baseline<strong>{_score(baseline.get('score'))}</strong></div>
<div>Selected search score<strong>{_score((state.get('best') or {}).get('score'))}</strong></div>
<div>Recorded cycles<strong>{len(state['cycles'])}</strong></div></div>
<p class="note">These are observations from the configured evaluator. Contract completion, score improvement,
and scientific support are different judgments. A scripted run demonstrates orchestration only.
Audit checks tracked artifacts and recomputes recorded evaluation summaries against the frozen seed lists.
Scientific validity and execution isolation require separate evidence.</p>
<h2>Search history</h2><div class="scroll"><table><thead><tr><th>Cycle</th><th>Idea</th><th>State</th>
<th>Score</th><th>Correct</th><th>Contract complete</th><th>Promoted</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<h2>Frozen final comparison</h2><p>Baseline: <b>{_score(final_baseline.get('score'))}</b> ·
Selected: <b>{_score(final_selected.get('score'))}</b></p>
<p><b>Final correctness:</b> baseline = {_text(final_baseline.get('correct', 'unavailable'))};
selected = {_text(final_selected.get('correct', 'unavailable'))}.</p>
<p><b>Final rubrics:</b> baseline = {_text(json.dumps(final_baseline.get('rubrics', {})))};
selected = {_text(json.dumps(final_selected.get('rubrics', {})))}.</p>
<p>Complete means the scheduled evaluations finished. Any <b>false</b> correctness result disqualifies
that final score as evidence of a valid solution, regardless of the search ranking.</p>
<p>Selected SHA-256: <code>{_text(final.get('selected_sha256', 'not sealed'))}</code></p>
<p>Final scores describe the prespecified final workload. They are not compared directly with search scores.
No confidence interval or generalization claim is inferred from these seed means.</p>
<h3>Final baseline evidence</h3>{_evidence(final_baseline)}
<h3>Final selected evidence</h3>{_evidence(final_selected)}
<h2>Cycle evidence</h2>{''.join(details)}
<details><summary>All retained evaluation artifacts, including partial and failed attempts</summary>
<ul>{''.join(artifact_rows)}</ul></details>
<h2>Budget accounting</h2><pre>{_text(json.dumps(state['used'], indent=2))}</pre>
<p>Monetary cost and token usage are unknown; these limits count calls and evaluator invocations.</p>
<p><b>Campaign error:</b> {_text(state.get('error') or 'none recorded')}</p>
<footer><a href="claims.json">Observation-to-evidence map</a> · <a href="state.json">Complete run state</a>
<p>Local, trusted-process prototype. Final evaluation is excluded from agent payloads, not hidden by a security sandbox.</p></footer>
</main></body></html>'''
    (run_dir / "claims.json").write_text(json.dumps(claims, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    destination = run_dir / "report.html"
    destination.write_text(report, encoding="utf-8")
    return destination
