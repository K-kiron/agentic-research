"""Reviewer-local discovery, sealed reports and the evidence released for revision."""

from . import paper_reading as reading
from . import reviewer_search as search
from .paper_evidence import _PRIVATE

CALLS = 48
REPORT = """
This is an independent investigation of the submitted prose. Only your own literature is
available. Assess what it corroborates, contradicts or qualifies. Do not claim to have
verified the author's bibliography. The citations audit concerns your own evidence links.
Return gap=null. In addition to the review and audit, return exactly these extra keys:
refs: a list of all source IDs in your evidence.sources, each once, or [] if empty.
checks: an array of {claim,verdict,refs,reason}. Use claim IDs from claims, at most once
per claim, only where an external passage directly bears on a statement. Verdict is
supports, qualifies or contradicts. Each check needs a nonempty list of relevant source
IDs from refs and a concrete, single-line reason (at most 800 characters). Omit unmatched
claims. Do not treat lack of evidence as contradiction. If refs is empty use checks=[].
Prioritize counterexamples, negative results, measurement differences and scope limits.
Do not suggest that external papers can verify the actual observations of this experiment."""
REVISION = """
Address every independent report, including contrary and null evidence. Respond to the
supplied review IDs exactly. Use the source IDs in evidence.sources for the article.
review_aliases maps overlapping reviewer references to those IDs. Distinguish evidence
coverage from support and do not claim that all literature was checked. Keep the review
process out of the article. No digits, source labels or numerical claims in the prose.
Put source IDs only in refs and quotes. Avoid claims of significance or priority.
Use up to four paragraphs per section, grouping related comparisons when needed."""
FINAL = """
This is the check of the revised manuscript. Verify it against its submitted references
and your own independent evidence. Do not infer any other reviewer's verdict. Return
gap=null because the search budget is closed. Record remaining problems in the audit
and recommendation. Never infer that similar results prove the same mechanism."""


def configure(panel, choices, profiles):
    if not isinstance(choices, list) or len(choices) != 3:
        raise ValueError("Expected three reviewer choices")
    result = []
    for member, choice in zip(panel[1:], choices, strict=True):
        if (not isinstance(choice, dict) or choice.keys() != {"profile", "strategy"}
                or not isinstance(choice["profile"], str) or choice["profile"] not in profiles
                or not isinstance(choice["strategy"], str) or not choice["strategy"].isprintable()
                or not choice["strategy"].strip() or len(choice["strategy"]) > 500
                or _PRIVATE.search(choice["strategy"])):
            raise ValueError("Select an available model and a short public search strategy")
        result.append(dict(member, profile=choice["profile"], strategy=choice["strategy"].strip()))
    return result


def begin(s, reviewers, parent):
    version = len(s["drafts"])
    s["independent"] = dict(version=version, parent=parent, reviewers=reviewers,
                            limit=s["calls"] + CALLS, pi_revision=False, reports=[],
                            trails=[search.new(i) for i in range(1, 4)])
    s["target"] = version + 1


def validate_panel(s, profiles):
    """A restored seat must retain its original identity, role, budget and trail."""
    cycle = s["independent"]
    choices = [dict(profile=m["profile"], strategy=m["strategy"]) for m in cycle["reviewers"]]
    if (configure(s["panel"], choices, profiles) != cycle["reviewers"]
            or [t["seat"] for t in cycle["trails"]] != [1, 2, 3]
            or not 1 <= cycle["version"] <= len(s["drafts"]) or len(cycle["reports"]) > 3):
        raise ValueError("Invalid reviewer configuration")
    for seat, report in enumerate(cycle["reports"], 1):
        if (report["reviewer"] != cycle["reviewers"][seat-1]["name"]
                or report["id"] != f"v{cycle['version']}-i{seat}"
                or (not cycle.get("adaptive") and cycle["trails"][seat-1]["row"]["phase"] != "done")):
            raise ValueError("Invalid reviewer assignment")
        validate_checks(s, seat, report)


def panel(s):
    if "independent" in s:
        return [s["panel"][0], *s["independent"]["reviewers"]]
    return s["panel"]


def claims(draft):
    result = []
    for section in ("related_work", "discussion", "conclusion"):
        for paragraph in draft["sections"][section]:
            result.append(dict(id=f"C{len(result)+1}", section=section, text=paragraph["text"]))
    return result


def submitted(s):
    return s["drafts"][s["independent"]["version"] - 1]["draft"]


def next_step(s):
    cycle = s["independent"]
    index = len(cycle["reports"])
    if index == 3:
        return None
    trail = cycle["trails"][index]
    return search.next_step(trail) or dict(kind="report", seat=index+1, label="封存独立审读意见")


def packet(s, evidence, step, instructions, focus):
    # Build from positive lists. A peer's queries, notes, votes, configuration, the
    # writer's literature and even the manuscript's embedded quotations are absent.
    draft = submitted(s)
    study = {key: evidence[key] for key in ("question", "plan", "receipt", "pairs", "mode")}
    prose = {name: [p["text"] for p in paragraphs] for name, paragraphs in draft["sections"].items()}
    payload = dict(evidence=study, manuscript=dict(title=draft["title"], sections=prose))
    if step["kind"] != "report":
        return dict(payload, **step["payload"])
    trail = s["independent"]["trails"][step["seat"]-1]
    rounds = seat_rows(trail)
    study["sources"] = seat_sources(trail)
    if "rounds" in trail:
        payload.update(prior_checks=trail["checks"], search_outcome=trail["reason"])
        instructions += """
Preserve prior_checks in checks, including their references and verdicts. Compare any
newly verified evidence too. Background-only sources cannot justify a check. Do not
assume that a PI decision to close retrieval means the remaining gaps are resolved."""
    return dict(payload, focus=focus, independent_report=True, claims=claims(draft),
                instructions=instructions + REPORT, passage_context=context(rounds))


def _refs(ids, allowed):
    return (isinstance(ids, list) and all(isinstance(key, str) and key in allowed for key in ids)
            and len(ids) == len(set(ids)))


def validate_checks(s, seat, answer):
    trail = s["independent"]["trails"][seat-1]
    sources = seat_sources(trail)
    allowed = {src["id"] for src in sources}
    refs, checks = answer.get("refs"), answer.get("checks")
    if not _refs(refs, allowed) or set(refs) != allowed or not isinstance(checks, list):
        raise ValueError("List all and only your verified source IDs under refs and provide checks")
    todo = {item["id"] for item in claims(submitted(s))}
    if "rounds" in trail:
        allowed -= {src["id"] for src in sources if src["relation"] == "background"}
    for check in checks:
        if (not isinstance(check, dict) or check.keys() != {"claim", "verdict", "refs", "reason"}
                or not isinstance(check["claim"], str) or check["claim"] not in todo
                or check["verdict"] not in ("supports", "qualifies", "contradicts")
                or not check["refs"] or not _refs(check["refs"], allowed)
                or not isinstance(check["reason"], str) or not check["reason"].isprintable()
                or not check["reason"].strip() or len(check["reason"]) > 800):
            raise ValueError("Use unique claim IDs and cite only full-text passages from your own search")
        todo.remove(check["claim"])
    for prior in trail.get("checks", []):
        if not any(c["claim"] == prior["claim"] and c["verdict"] == prior["verdict"]
                   and set(prior["refs"]) <= set(c["refs"]) for c in checks):
            raise ValueError("Preserve the existing comparisons from prior_checks")


def seat_rows(trail):
    if "rounds" in trail:
        return trail["rounds"]
    return [trail["row"]] if trail["row"] else []


def seat_sources(trail):
    return [src for row in seat_rows(trail) for src in reading.output(row)]


def rows(cycle):
    return [r for t in cycle["trails"] for r in seat_rows(t)]


def prior_rows(s):
    return [row for panel in s.get("prior_panels", []) for row in rows(panel)]


def context(rounds):
    return {p["source_id"]: reading.passage_context(p) for row in rounds
            for p in row["papers"] if p["status"] == "read" and p["notes"]}


def revision_check(payload, cycle, seat, author_rows, draft, previous=()):
    """A referee can inspect the manuscript's actual citations and their own prior reading."""
    evidence = payload["evidence"]
    own = cycle["trails"][seat-1]
    own_sources = seat_sources(own)
    aliases = {s["id"]: evidence["review_aliases"][s["id"]] for s in own_sources}
    refs = {s["id"]: s for row in author_rows for s in reading.output(row)}
    articles = {p["source_id"]: p for row in [*author_rows, *previous, *rows(cycle)] for p in row["papers"]}
    windows = context(author_rows)
    sources = []
    for source in evidence["sources"]:
        key = source["id"]
        if source["kind"] != "full text" or key not in draft["citations"]:
            sources.append(source)
            continue
        citation = draft["citations"][key]
        window = reading.passage_context(dict(text=articles[key]["text"], notes=[citation]))[0]
        if key not in refs:
            refs[key] = dict(source, excerpt=citation["quote"], offsets=[citation["offset"]])
        elif citation["quote"] not in refs[key]["excerpt"]:
            refs[key]["excerpt"] += "\n" + citation["quote"]
            refs[key]["offsets"].append(citation["offset"])
        if not any(p["start"] <= citation["offset"] and citation["quote"] in p["text"]
                   for p in windows.get(key, [])):
            windows.setdefault(key, []).append(window)
        sources.append({k: v for k, v in refs[key].items() if k not in ("comparison", "relation", "limitation")})
    packet = {k: v for k, v in evidence.items() if k not in ("literature", "review_aliases")}
    payload.update(evidence=dict(packet, sources=sources), own_report=cycle["reports"][seat-1],
                   own_sources=own_sources, own_aliases=aliases, passage_context=windows,
                   own_context=context(seat_rows(own)))


def combined(cycle, evidence):
    """Keep independent provenance but cite an identical article only once."""
    sources = [dict(source) for source in evidence["sources"]]
    articles = {(p["paper_id"], p["sha256"]): p for p in sources if p["kind"] == "full text"}
    aliases = dict(evidence.get("review_aliases", {}))
    for row in rows(cycle):
        for source in reading.output(row):
            key = source["paper_id"], source["sha256"]
            if key not in articles:
                articles[key] = source
                sources.append(source)
            else:
                original = articles[key]
                for offset, line in zip(source["offsets"], source["excerpt"].splitlines(), strict=True):
                    if offset not in original["offsets"]:
                        original["offsets"] = [*original["offsets"], offset]
                        original["excerpt"] += "\n" + line
            aliases[source["id"]] = articles[key]["id"]
    constraints = [c for c in evidence["constraints"] if "No independent bibliography search" not in c]
    limit = "Reviewer searches are bounded. Coverage does not imply agreement or priority."
    if limit not in constraints:
        constraints.append(limit)
    return dict(evidence, sources=sources, constraints=constraints, review_aliases=aliases,
                literature=evidence.get("literature", []))


def public(s):
    cycle = s.get("independent")
    if not cycle:
        return None
    reports = cycle["reports"]
    revealed = len(reports) == 3
    trails = [dict(search.public(t), sealed=t["seat"] <= len(reports)) for t in cycle["trails"]]
    coverage, caution = None, ""
    if revealed:
        coverage = search.coverage(cycle["trails"])
        targets = claims(submitted(s))
        for target in targets:
            target["checks"] = [dict(check, seat=seat) for seat, report in enumerate(reports, 1)
                                for check in report["checks"] if check["claim"] == target["id"]]
        covered = sum(bool(c["checks"]) for c in targets)
        coverage.update(claims=targets, covered=covered)
        final = s["drafts"][-1]["reviews"]
        if (cycle.get("closure") or coverage["gaps"] or covered < len(targets) or coverage["contradicts"]
                or any(c["verdict"] == "contradicts" for r in reports for c in r["checks"])
                or any(r["recommendation"] != "accept" or r["audit"]["citations"] != "verified"
                       or r["audit"]["novelty"] != "bounded" for r in reports + final if "audit" in r)):
            caution = "存在未覆盖段落、反证或审读保留意见。请说明如何处理后再批准。"
    return dict(version=cycle["version"], revealed=revealed, trails=trails, coverage=coverage,
                reports=reports if revealed else [], caution=caution)
