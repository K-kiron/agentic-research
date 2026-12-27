"""Supplement a sealed study with a bounded, separately authorized literature trail."""

import hashlib
import re

from . import paper_reading as reading
from . import paper_independent as independent
from .workspace_lab import digest

CALLS = 40
ROUNDS = 2
_GAP = """gap must be null or exactly {"question":string,"queries":[string]}.
Identify a material attribution, comparison or prior-work question that can be answered from literature.
For questions about an existing full-text citation, name its L label in the question to trigger
a targeted reread of that paper. Keep citation labels out of public search queries.
Queries are public. Supply one or two DIFFERENT short plain English keyword phrases (2 to 8 words,
letters, digits, spaces and hyphens only). All keywords must match. Prefer just two words for the
phenomenon and a second query adding one specific term. Avoid stop words such as and, or, not.
No private text, personal details, exact study identifiers, secrets, URLs or operators.
Never propose an experiment or a search to replace missing measurements. Use null for those limits."""
_PLAN = """As the paper's author audit the supporting evidence and the closest prior work.
Inspect the supplied draft and previous concerns if present. Treat a local note as secondary evidence.
If primary support or a meaningful novelty comparison is missing, request a targeted search.
If prior queries failed try different, broader search terms. Return exactly a single JSON object with
rationale (one line up to 800 characters) and gap. """ + _GAP

REVIEW = """
Also return two additional required keys, audit and gap. Independently check whether the cited
passages support the text they accompany. Compare the closest precedent, actual intervention,
outcome and scope. Do not accept unsupported citations or priority claims. audit is exactly
{"citations":"verified"|"unsupported"|"uncertain","novelty":"bounded"|"overstated"|"uncertain",
"reason":string}. Give a concrete one-line reason (up to 800 characters) referencing the relevant
sources. Check actual excerpts, treating the reader's interpretations as fallible. Use gap for a
remaining, actionable literature need only. A different dataset, missing
experimental controls or a non-exhaustive search alone need not trigger more retrieval. """ + _GAP

WRITE = """
Sources with L labels are passages verified against newly retrieved articles. In related_work
cite EACH supplied L source, compare its task, method or result with this study, and explain what
is already known and what remains distinctive or uncertain. Address contrary evidence explicitly.
Use only findings supported by the passages. A quote must be a verbatim single-line substring of
the corresponding excerpt. Include the L labels in quotes as well as all cited S labels.
Do not describe the literature as limited to local notes if full texts are available. If no L
sources are available, acknowledge the limited evidence and narrow any claims about prior work.
Do not claim priority, uniqueness or an exhaustive search. Never treat missing experiment
diagnostics as something a paper can resolve. Preserve the registered outcome and any deviations."""


def begin(s, reader, parent_hash):
    s["research"] = dict(reader=reader, parent=parent_hash,
                         limit=s["calls"] + CALLS, plans=[], rounds=[], gaps=[],
                         pending=True, pi_revision=False)
    s["target"] = len(s["drafts"]) + 2


def readings(research, count=None):
    rounds = research.get("rounds", [])[:count]
    if len(rounds) == 2 and rounds[1].get("rechecks"):
        rounds[0] = reading.with_rechecks(rounds[0], rounds[1]["rechecks"])
    return rounds


def evidence_for(base, research, count=None):
    """Earlier versions are always rebuilt from their own completed round prefix."""
    if not research:
        return base
    rounds = readings(research, count)
    sources = list(base["sources"])
    comparisons = []
    for row in rounds:
        if row["phase"] == "done":
            sources.extend(reading.output(row))
            comparisons.append(dict(question=row["gap"]["question"], assessment=row["assessment"]))
    constraints = [c for c in base["constraints"] if "No independent bibliography search" not in c]
    constraints.append("Literature comparisons cover only the cited material. Priority is unverified.")
    return dict(base, sources=sources, constraints=constraints, literature=comparisons)


def next_number(s):
    rows = independent.prior_rows(s) + s.get("claims", {}).get("rounds", [])
    if cycle := s.get("independent"):
        rows += independent.rows(cycle)
    return max([5] + [r["number"] for r in rows]) + 1


def with_claims(s, evidence, count=None):
    rounds = s.get("claims", {}).get("rounds", [])[:count]
    if not rounds:
        return evidence
    sources = list(evidence["sources"])
    for row in rounds:
        sources.extend(reading.output(row))
    if len({src["id"] for src in sources}) != len(sources):
        raise ValueError("Repeated source identifier")
    if len(sources) == len(evidence["sources"]):
        return evidence
    return dict(evidence, sources=sources, literature=evidence.get("literature", []),
                constraints=[t for t in evidence["constraints"] if "No independent bibliography search" not in t])


def claim_context(s, evidence, rows=None):
    """Resolve both sides of each excerpt from the verified article, including merged aliases.

    Candidate checks can inspect every window. Only selected spans travel with a submitted draft.
    """
    if rows is not None:
        selected = {link["id"] for row in rows for claim in row["claims"] for link in claim["links"]}
        if not any(key.endswith((".before", ".after")) for key in selected):
            return {k: v for k, v in evidence.items() if k != "claim_context"}
    rounds = readings(s.get("research", {})) + independent.prior_rows(s)
    if "independent" in s:
        rounds.extend(independent.rows(s["independent"]))
    rounds.extend(s.get("claims", {}).get("rounds", []))
    articles = {(p["id"], p["sha256"]): p["text"] for r in rounds for p in r["papers"]
                if p["status"] == "read" and p["notes"]}
    context = {}
    for source in evidence["sources"]:
        if source["kind"] != "full text":
            continue
        text = articles.get((source["paper_id"], source["sha256"]))
        if not text or hashlib.sha256(text.encode()).hexdigest() != source["sha256"]:
            raise ValueError("Unverified claim context")
        lines = source["excerpt"].split("\n")
        for index, (quote, offset) in enumerate(zip(lines, source["offsets"], strict=True), 1):
            if not text.startswith(quote, offset):
                raise ValueError("Claim excerpt moved")
            window, = reading.passage_context(dict(text=text, notes=[dict(offset=offset, quote=quote)]))
            end = offset + len(quote)
            for side, start, stop in (("before", window["start"], offset),
                                      ("after", end, window["start"] + len(window["text"]))):
                key = f"{source['id']}.{index}.{side}"
                span = text[start:stop]
                if span.strip() and (rows is None or key in selected):
                    context[key] = dict(offset=start + len(span) - len(span.lstrip()), quote=span.strip())
    return dict(evidence, claim_context=context) if context else evidence


def for_candidate(s, base, count=None, *, history=None):
    ref = history or {}
    evidence = base if ref.get("base_only") else evidence_for(base, s.get("research"), ref.get("research_count"))
    if "independent" in s:
        panels = [*s.get("prior_panels", []), s["independent"]]
        for panel in panels[:ref.get("panel_count")]:
            evidence = independent.combined(panel, evidence)
    return claim_context(s, with_claims(s, evidence, count))


def version_inputs(s, base, draft):
    if "reading_rounds" not in draft:
        return base
    evidence = base if draft.get("base_only") else evidence_for(base, s.get("research"), draft["reading_rounds"])
    if draft.get("independent_review"):
        for panel in [*s.get("prior_panels", []), s["independent"]]:
            if panel["version"] < draft["version"]:
                evidence = independent.combined(panel, evidence)
    evidence = with_claims(s, evidence, draft.get("claim_rounds", 0))
    if "claim_rows" in draft:
        evidence = claim_context(s, evidence, draft["claim_rows"])
    if (draft["input_sha256"] != digest(evidence) or
            draft["citations"] != citations(evidence, draft["draft"])):
        raise ValueError("Manuscript inputs changed")
    return evidence


def citations(evidence, draft):
    """Locate each cited quotation within one verified span, in Unicode code points."""
    positions = {}
    for source in evidence["sources"]:
        if source["kind"] != "full text":
            continue
        key = source["id"]
        quote = draft["quotes"][key]
        for line, offset in zip(source["excerpt"].split("\n"), source["offsets"], strict=True):
            if quote in line:
                positions[key] = dict(offset=offset + line.index(quote), quote=quote, sha256=source["sha256"])
                break
        if key not in positions:
            raise ValueError("Use an exact quote from one verified passage")
    return positions


def public(research):
    if not research:
        return dict(enabled=False, rounds=[], gaps=[], caution="")
    rounds = []
    for row in research["rounds"]:
        info = reading.public(row)
        rounds.append(dict(info, question=row["gap"]["question"], queries=info["searches"],
                           note=info["assessment"].get("unresolved", "")))
    return dict(enabled=True, rounds=rounds, gaps=research["gaps"], plans=research["plans"])


def caution(s):
    if not (research := s.get("research")):
        return ""
    if any(g["status"] == "unresolved" for g in research["gaps"]):
        return "仍有文献缺口未解决。请保留局限并说明批准依据。"
    if s["drafts"] and any("uncertain" in r.get("audit", {}).values() for r in s["drafts"][-1]["reviews"]):
        return "引证或创新性仍有不确定性，批准须说明理由。"
    return ""


def can_approve(draft):
    for review in draft["reviews"]:
        audit = review.get("audit", {})
        if (review["recommendation"] == "reject" or audit.get("citations") == "unsupported"
                or audit.get("novelty") == "overstated"):
            return False
    return len(draft["reviews"]) == 3


def _line(text):
    return isinstance(text, str) and text.isprintable() and text.strip() and len(text) <= 800


def review_fields(answer):
    audit = answer.get("audit")
    if (not isinstance(audit, dict) or audit.keys() != {"citations", "novelty", "reason"}
            or audit["citations"] not in ("verified", "unsupported", "uncertain")
            or audit["novelty"] not in ("bounded", "overstated", "uncertain")
            or not _line(audit["reason"]) or "gap" not in answer):
        raise ValueError("Include a citation and novelty audit, its reason, and gap")
    return dict(audit=audit, gap=reading.validate_gap(answer["gap"]) if answer["gap"] is not None else None)


def _queue(research, gap, origin):
    prior = {q.casefold() for r in research["rounds"] for q in r["gap"]["queries"]}
    queries = [q for q in gap["queries"] if q.casefold() not in prior]
    entry = dict(origin=origin, question=gap["question"], status="unresolved")
    research["gaps"].append(entry)
    if not queries or len(research["rounds"]) >= ROUNDS or (
            research["rounds"] and research["rounds"][-1]["phase"] != "done"):
        return False
    number = len(research["rounds"]) + 1
    row = reading.new_round(dict(gap, queries=queries), origin, number)
    if research["rounds"]:
        labels = set(re.findall(r"\bL\d+[AB]\b", gap["question"].upper()))
        row["rechecks"] = [
            dict(source_id=p["source_id"], processed=0, chunks=p["chunks"], notes=[])
            for p in research["rounds"][-1]["papers"]
            if p["status"] == "read" and p["notes"] and p["source_id"] in labels
        ]
    research["rounds"].append(row)
    entry.update(status="reading", number=number)
    return True


def writing_instructions(research):
    if len(research["rounds"]) == ROUNDS:
        return WRITE
    return WRITE + """
Only if writing reveals a NEW material gap requiring literature, you may defer this draft by
returning exactly {"gap":{"question":string,"queries":[string]}} instead. Do not repeat completed
searches. Otherwise supply the requested manuscript without a gap field. """ + _GAP


def defer_draft(s, answer):
    loop = s["research"]
    gap = reading.validate_gap(answer["gap"])
    if len(loop["rounds"]) >= ROUNDS or not _queue(loop, gap, s["panel"][0]["name"]):
        raise ValueError("No new literature round available. Submit the complete draft and state the limitation.")


def after_panel(s):
    """Do not share any review with a peer. Only act on gaps after all three reports."""
    if not (research := s.get("research")):
        return
    for review in s["drafts"][-1]["reviews"]:
        if review["gap"] and _queue(research, review["gap"], review["id"]):
            # A new comparison must reach the writer and a fresh panel before PI approval.
            s["target"] = max(s["target"], len(s["drafts"]) + 1)


def next_step(s, evidence):
    research = s.get("research")
    if not research:
        return None
    if research["pending"]:
        last = s["drafts"][-1] if s["drafts"] else None
        payload = dict(reading_task="plan", instructions=_PLAN, draft=last["draft"] if last else None,
                       reviews=last["reviews"] if last else [],
                       prior_queries=[row["gap"] for row in research["rounds"]],
                       pi_guidance=next(d["reason"] for d in s["decisions"] if d["action"] == "explore"))
        return dict(kind="plan", label="核对引证与最接近的研究", payload=payload)
    if research["rounds"]:
        if len(research["rounds"]) == 2 and (step := reading.revisit_step(*research["rounds"])):
            return step
        attempted = [p["id"] for r in research["rounds"][:-1] for p in r["papers"]]
        return reading.next_step(research["rounds"][-1], dict(evidence, attempted_ids=attempted))


def record(s, step, answer):
    research = s["research"]
    if step["kind"] == "revisit":
        reading.record_revisit(*research["rounds"], step, answer)
        return
    if step["kind"] == "plan":
        if not isinstance(answer, dict) or answer.keys() != {"rationale", "gap"} or not _line(answer["rationale"]):
            raise ValueError("Expected rationale and gap")
        gap = reading.validate_gap(answer["gap"]) if answer["gap"] is not None else None
        research["plans"].append(dict(rationale=answer["rationale"], gap=gap))
        research["pending"] = False
        if gap:
            _queue(research, gap, s["panel"][0]["name"])
        return
    row = research["rounds"][-1]
    reading.apply(row, step, answer)
    if row["phase"] == "done":
        sources = reading.output(row)
        gap = next(g for g in research["gaps"] if g.get("number") == row["number"])
        gap["status"] = "checked" if sources else "unresolved"
        if not sources and len(research["rounds"]) < ROUNDS:
            research["pending"] = True


def export_state(s):
    """Retain the provenance and short quotations, not copies of entire third-party works."""
    s = {key: value for key, value in s.items() if key != "approved_prefix"}
    if c := s.get("claims"):
        public = {k: v for k, v in c.items() if k not in ("approved", "rounds")}
        s = dict(s, claims=dict(public, rounds=[reading.public(r) for r in c["rounds"]]))
    if cycle := s.get("independent"):
        s = dict(s, independent={**cycle, **independent.public(s)})
        if "prior_panels" in s:
            s["prior_panels"] = [{**p, **independent.public(dict(s, independent=p))}
                                 for p in s["prior_panels"]]
    if not (research := s.get("research")):
        return s
    return dict(s, research=dict(research, rounds=[reading.public(r) for r in research["rounds"]]))
