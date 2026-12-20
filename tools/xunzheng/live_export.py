"""Offline chronology for the first paired trial. No code in the archive is loaded.

ledgerSeq follows usage.jsonl verbatim. seq also counts protocol milestones. A
reservation is not a response. Only a successful, retained answer releases data.
The ten anonymous drafts become available as one set at the last successful draft.
The four local steps (assembling decks, combining rankings, freezing choices and
evaluating interventions) have no API rows or timestamps. Their playback positions
are derived from dependencies and the original protocol, not measured timings.
"""

import json
import re
from collections import Counter, defaultdict

from evidence import FIELDS, check, run_cli
from export import build_data


def checked_data(ev, output_directory):
    """Permit local annotations, but bind every recorded field to this exact archive."""
    payload = (output_directory / "data.js").read_text("utf-8").strip()
    check(payload.startswith("window.TRIALS=") and payload.endswith(";"), "data.js assignment")
    data = json.loads(payload[len("window.TRIALS="):-1])
    expected = build_data(ev)
    for trial in data:
        trial["comment"] = None
        for card in trial["cards"]:
            card["note"] = card["level"] = None
    check(data == expected, "data.js out of sync with the supplied archive")
    return expected


VOTE = re.compile(r"arena_([0-5])_judge_([1-3])(_format)?")


def who(tag):
    if tag.startswith(("plain_", "spark_", "direct_")):
        return 0
    if tag.startswith(("arena_draft_", "arena_edit_", "arena_audit_")):
        return 1
    if VOTE.fullmatch(tag):
        return 2
    if tag.startswith("review_"):
        return 3
    raise ValueError("Unexpected request tag")


def ledger(ev, data):
    """Use the validated pair numbers without serializing original identifiers or request keys."""
    questions = {d["id"]: d["q"] for d in data}
    events = []
    for n, raw in enumerate(ev.usage, 1):
        tag = raw["tag"]
        e = dict(q=questions[raw["case"]], role=who(tag), kind="call", tag=tag, status=raw["status"],
                 id=ev.numbers[raw["id"]], ledgerSeq=n, model=raw["model"])
        if raw["status"] == "ok":
            e.update(inputTokens=raw["prompt_tokens"], outputTokens=raw["completion_tokens"])
        events.append(e)
    return events


def mark(e, kind, **extra):
    check(e["status"] == "ok" and e["kind"] == "call", "duplicate release", e["tag"])
    e.update(kind=kind, **extra)


def authoring(d, ok):
    # export_case has checked each retained answer, including the freeze of both pools.
    mark(ok[d["plain"][0]["tag"]], "plain")
    for index, step in enumerate(d["spark"]):
        mark(ok[step["tag"]], "spark", stage=index)
    for tag, e in ok.items():
        direct = re.fullmatch(r"direct_([03])_\d+", tag)
        review = re.fullmatch(r"review_([01])_([01])_\d+", tag)
        if direct:
            half = int(direct[1]) // 3
            mark(e, "direct", half=half)
        if review:
            # Model and presentation order determine score slots, not finish order.
            mark(e, "review", review=2 * int(review[1]) + int(review[2]))


def editing(ev, d, ok):
    case = d["id"]
    drafts = ev.case_file(case, "arena/drafts.json")["cards"]
    check(len(drafts) == 10, "draft set", case)
    responses = []
    for slot, card in drafts.items():
        tag = "arena_draft_" + slot
        ans = ev.answer(case, tag)
        check({f: ans[f].strip() for f in FIELDS} == card, "draft", case, slot)
        responses.append(ok[tag])
    mark(max(responses, key=lambda e: e["ledgerSeq"]), "draft")
    attempt = ev.case_file(case, "arena/decks.json")["attempt"]
    edit, audit = f"arena_edit_{attempt}", f"arena_audit_{attempt}"
    check(ev.inputs(case, edit)["drafts"] == drafts, "editor input", case)
    mark(ok[edit], "pre")
    mark(ok[audit], "post")


def votes(ev, d, ok):
    # Malformed responses followed by format repairs are not the final ballots.
    case = d["id"]
    for i, card in enumerate(d["cards"]):
        for j, shown in enumerate(card["votes"], 1):
            base = f"arena_{i}_judge_{j}"
            tag = base
            if base + "_format" in ok:
                tag += "_format"
                check(ev.inputs(case, tag)["previous"] == ev.answer(case, base)
                      and ok[base]["ledgerSeq"] < ok[tag]["ledgerSeq"], "format chain", case, tag)
            check(shown["order"] == ev.answer(case, tag)["order"] and
                  shown["sequence"][shown["rank"] - 1] == card["label"], "display ballot", case, tag)
            mark(ok[tag], "vote", card=i, round=j)


def milestone(q, role, kind):
    return dict(q=q, role=role, kind=kind, tag=kind, status="derived")


def build(ev, output_directory):
    data = checked_data(ev, output_directory)
    events = ledger(ev, data)
    by_q = defaultdict(list)
    for e in events:
        by_q[e["q"]].append(e)
    after = {}
    for d in data:
        q = d["q"]
        rows = by_q[q]
        ok = {e["tag"]: e for e in rows if e["status"] == "ok"}
        authoring(d, ok)
        editing(ev, d, ok)
        votes(ev, d, ok)
        retained = [e for e in rows if e["kind"] != "call"]
        timeline = [e["kind"] for e in retained]
        check(Counter(timeline) == dict(plain=1, spark=len(d["spark"]), draft=1, pre=1, post=1,
                                       vote=18, direct=2, review=4), "release counts", q)
        check([e["stage"] for e in retained if e["kind"] == "spark"] == list(range(len(d["spark"])))
              and sorted(e["half"] for e in retained if e["kind"] == "direct") == [0, 1]
              and sorted(e["review"] for e in retained if e["kind"] == "review") == [0, 1, 2, 3],
              "release slots", q)
        check(max(e["ledgerSeq"] for e in retained if e["kind"] in {"plain", "spark"}) <
              min(e["ledgerSeq"] for e in rows if e["tag"].startswith(("direct_", "arena_", "review_"))),
              "generation boundary", q)
        check(timeline.index("draft") < timeline.index("pre") < timeline.index("post"), "edit order", q)
        post = retained[timeline.index("post")]["ledgerSeq"]
        check(post < min(e["ledgerSeq"] for e in rows if e["role"] == 2), "deck boundary", q)
        check(rows[-1]["kind"] == "vote", "selection boundary", q)
        after[post] = milestone(q, 1, "final")
        after[rows[-1]["ledgerSeq"]] = milestone(q, 2, "selection")

    playback = []
    for e in events:
        playback.append(e)
        if e["ledgerSeq"] in after:
            playback.append(after[e["ledgerSeq"]])
    playback.append(milestone(0, 3, "freeze"))
    for phase in ("pilot", "holdout"):
        playback.extend(milestone(d["q"], 3, phase) for d in data if d["pilot"] is not None)
    playback.append(milestone(0, 3, "done"))
    for seq, e in enumerate(playback, 1):
        e["seq"] = seq
    check(len(playback) == 1916, "event count")
    check(all(re.fullmatch(r"[A-Za-z0-9_.-]+", val) for e in playback for val in e.values()
              if isinstance(val, str)), "unexpected text")
    check(all(e["kind"] == "call" for e in playback if e["status"] in {"reserved", "failed"}),
          "early release")
    return playback


if __name__ == "__main__":
    run_cli("live-events.js", "LIVE_EVENTS", build)
