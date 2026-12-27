"""PI-funded follow-up investigations, independent of the sealed experiment."""

import re

from . import adaptive_search as search
from . import paper_independent as independent
from . import paper_reading as reading
from .paper_research import readings

# Three reports and up to two rounds of writing + three reviews, each with one correction.
FINAL_ATTEMPTS = 2 * (3 + 2 * 4)
# Reserve space in the bounded checkpoint for the final reports and revisions.
SEARCH_BYTES = 56_000_000


def targets(s):
    """Map disputes by citation, and prior comparisons by exact paragraph, never by position."""
    draft = s["drafts"][-1]["draft"]
    disputed = set()
    for version in s["drafts"]:
        for review in version["reviews"]:
            audit = review.get("audit", {})
            if audit.get("citations") in ("uncertain", "unsupported"):
                # The audit often lists verified sources too. Use only explicit requests for correction.
                disputed.update(re.findall(r"\b(?:L\d+[AB]|S\d+)\b", review["request"]))
    covered, opposed = set(), set()
    if s.get("independent"):
        checks = independent.public(s)["coverage"]["claims"]
        for claim in checks:
            if claim["checks"]:
                covered.add((claim["section"], claim["text"]))
            for check in claim["checks"]:
                if check["verdict"] == "contradicts":
                    opposed.update(check["refs"])
    result = independent.claims(draft)
    for section in {c["section"] for c in result}:
        for item, paragraph in zip((c for c in result if c["section"] == section),
                                   draft["sections"][section], strict=True):
            refs = [r for r in paragraph["refs"] if r not in ("P", "R")]
            alerts = sorted(disputed.intersection(refs))
            item.update(refs=refs, disputed=alerts,
                        priority=bool(alerts or opposed.intersection(refs)) or (section, item["text"]) not in covered)
    return result


def archive(s):
    """Only references printed in this submission can be reopened by a reviewer."""
    citations = s["drafts"][s["independent"]["version"] - 1].get("citations", {})
    rows = readings(s.get("research", {})) + independent.prior_rows(s)
    return {p["source_id"]: p for r in rows for p in r["papers"] if p["source_id"] in citations
            and p["status"] == "read" and citations[p["source_id"]]["sha256"] == p["sha256"]}


def _references(s):
    papers = archive(s)
    refs = {ref for p in s["independent"]["targets"] for ref in p["disputed"]}
    return ({ref: papers[ref]["id"] if ref in papers else "" for ref in sorted(refs)},
            {ref: papers[ref]["sha256"] for ref in refs if ref in papers})


def passages(s, trail):
    """Show a submitted quotation for attribution checks only after this seat read that version."""
    draft = s["drafts"][s["independent"]["version"] - 1]
    citations = draft.get("citations", {})
    result = []
    for row in trail["rounds"]:
        for p in row["papers"]:
            if p["status"] != "read" or row["phase"] != "done":
                continue
            for ref, pid in trail["disputed_ids"].items():
                if pid == p["id"] and citations[ref]["sha256"] == p["sha256"]:
                    citation = citations[ref]
                    window = reading.passage_context(dict(text=p["text"], notes=[citation]))[0]
                    result.append(dict(ref=ref, source=p["source_id"], quote=citation["quote"], context=window))
    return result


def begin(s, reviewers, parent, budget, reason):
    points = targets(s)
    previous = s.get("independent")
    panels = s.setdefault("prior_panels", [])
    if previous:
        if previous.get("adaptive") and s["phase"] == "approved":
            # Restore this exact approved prefix for downloads while the next cycle is in progress.
            s["approved_prefix"] = dict(fields={key: s[key] for key in
                                             ("version", "phase", "message", "target", "calls")},
                                        lengths={k: len(s[k]) for k in ("drafts", "decisions", "events")},
                                        index=len(panels))
        panels.append(previous)
    trails = []
    s["independent"] = dict(adaptive=True, version=len(s["drafts"]), parent=parent, reviewers=reviewers,
                            limit=s["calls"] + 3 * budget + FINAL_ATTEMPTS, final_calls=0, started=s["calls"],
                            pi_revision=False, reports=[], trails=trails, targets=points)
    disputed, hashes = _references(s)
    for seat in range(1, 4):
        trail = search.new(seat)
        own = [r for p in panels for r in independent.seat_rows(p["trails"][seat-1])]
        trail.update(budget=budget, used=0, guidance=reason, disputed_ids=disputed, disputed_hashes=hashes,
                     prior_queries=[q["query"] for r in own for q in r["searches"]],
                     attempted_ids=[p["id"] for r in own for p in r["papers"]
                                    if p["status"] == "read" and p["id"] not in disputed.values()])
        trails.append(trail)
    s["target"] = len(s["drafts"]) + 1


def approved_prefix(s):
    info = s["approved_prefix"]
    index = info["index"]
    return dict(s, **info["fields"], **{k: s[k][:length] for k, length in info["lengths"].items()},
                independent=s["prior_panels"][index], prior_panels=s["prior_panels"][:index])


def decide(cycle, reason, extra):
    for trail in cycle["trails"]:
        if trail["status"] != "needs_pi":
            continue
        if extra:
            search.restart(trail, reason)
            trail["budget"] += extra
            cycle["limit"] += extra
        else:
            trail["status"] = "closed"
            cycle["closure"] = reason


def public(cycle):
    points = cycle["targets"]
    pending = []
    for t in cycle["trails"]:
        covered = {v["claim"] for v in t["checks"]}
        counter = {v["claim"] for v in t["checks"] if v["verdict"] == "contradicts"}
        counter.update(r["target"] for r in t["rounds"] if any(
            c["relation"] == "contradicts" for c in r["comparisons"]))
        counter.update(search.unresolved(t, points))
        pending.append(dict(seat=t["seat"], missing=[p["id"] for p in points if p["id"] not in covered],
                            disputed=[p["id"] for p in points if p["id"] in counter]))
    return dict(adaptive=True, pending=pending, targets=points,
                priorities=[p["id"] for p in points if p["priority"]])


def number(s):
    return 1 + max((r["number"] for r in independent.prior_rows(s) + independent.rows(s["independent"])),
                   default=5)


def next_step(s, *, full=False):
    """No fixed round count. Stop each seat separately and collect unresolved work for the PI."""
    cycle = s["independent"]
    for trail in cycle["trails"]:
        if trail["status"] != "active":
            continue
        if full:
            trail.update(status="needs_pi", reason="归档空间不足，请保留当前缺口结束检索。")
        elif trail["used"] >= trail["budget"]:
            trail.update(status="needs_pi", reason="本席额度已用尽，已保留检索与阅读断点。")
        else:
            return search.next_step(trail, cycle["targets"], number(s))
    if any(t["status"] == "needs_pi" for t in cycle["trails"]):
        return dict(kind="pause")
    if len(cycle["reports"]) < 3:
        return dict(kind="report", seat=len(cycle["reports"])+1, label="封存独立审读意见")
    return None


def charge(cycle, step):
    if step and step["kind"] != "report":
        trail = cycle["trails"][step["seat"]-1]
        if trail["used"] >= trail["budget"]:
            raise ValueError("Reviewer allowance exhausted")
        trail["used"] += 1
    else:
        if cycle["final_calls"] >= FINAL_ATTEMPTS:
            raise ValueError("Revision allowance exhausted")
        cycle["final_calls"] += 1


def validate(s):
    cycle = s["independent"]
    disputed, hashes = _references(s)
    targets = {p["id"]: p for p in cycle["targets"]}
    seen = {r["number"] for r in independent.prior_rows(s)}
    for t in cycle["trails"]:
        if (type(t["used"]) is not int or type(t["budget"]) is not int
                or not 0 <= t["used"] <= t["budget"] or t["budget"] < 1
                or t["disputed_ids"] != disputed or t["disputed_hashes"] != hashes
                or t["status"] not in ("active", "needs_pi", "sufficient", "closed")):
            raise ValueError("Invalid search checkpoint")
        sources = search.sources(t)
        for r in t["rounds"]:
            if r["number"] in seen or r["target"] not in targets:
                raise ValueError("Invalid round assignment")
            seen.add(r["number"])
            if ref := r.get("ref"):
                if (ref not in targets[r["target"]]["disputed"] or r["searches"] or len(r["papers"]) != 1
                        or r["papers"][0]["id"] != disputed[ref] or r["papers"][0]["sha256"] != hashes[ref]):
                    raise ValueError("Invalid archived citation")
        independent.validate_checks(s, t["seat"], dict(
            refs=[p["id"] for p in sources], checks=t["checks"]))
    allowed = cycle["started"] + sum(t["budget"] for t in cycle["trails"]) + FINAL_ATTEMPTS
    spent = s["calls"] - cycle["started"] + cycle.get("search", 0) + cycle.get("fetch", 0)
    if (not 0 <= cycle["final_calls"] <= FINAL_ATTEMPTS or cycle["limit"] != allowed
            or spent != sum(t["used"] for t in cycle["trails"]) + cycle["final_calls"]):
        raise ValueError("Reviewer usage does not match the checkpoint")
