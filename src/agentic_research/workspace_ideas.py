"""Import original proposals and their Arena ranks without issuing another model call."""

from pathlib import Path
from random import Random

from .agenda import validate_cards
from .contracts import text
from .core import _load, _lock
from .ideate import _brief, _retain
from .taste_budget import encoded, fingerprint


def import_ideas(directory, destination):
    root = Path(directory)
    paths = [root / name for name in ("input.json", "proposals.json", "arena/result.json", "brief.json")]
    if any(not p.is_file() or p.is_symlink() or p.stat().st_size > 2_097_152 for p in paths):
        raise ValueError("Expected a completed ideate directory")
    with _lock(root):
        manifest, proposals, result, winner = map(_load, paths)
    try:
        sources = manifest["sources"]
        topic = manifest["packet"]["topic"]
        brief = _brief(topic, sources, manifest["as_of"])
        abstracts = {s["id"]: text(s["abstract"], "abstract") for s in sources}
        original = proposals["cards"]
        if len(original) != 3 or proposals["hash"] != fingerprint(original):
            raise ValueError("Changed ideate proposals")
        rows = result["rows"]
        if len(rows) != 3:
            raise ValueError("Expected one comparison per proposal")
        for i, row in enumerate(rows):
            if (row.get("index", i) != i or len(row["ranks"]) != 3
                    or any(type(r) is not int or not 1 <= r <= 5 for r in row["ranks"])):
                raise ValueError("Invalid Arena ranks")
        order = [0, 1, 2]
        Random(manifest["seed"]).shuffle(order)
        order.sort(key=lambda i: sum(rows[i]["ranks"]))
        if order != result["rank_order"] or original[order[0]]["problem"] not in winner["topic"]:
            raise ValueError("Arena result does not match the retained winner")
        cards, scores = [], []
        for idea, row in zip(original, rows, strict=True):
            key = idea["protocol_id"]
            ids = idea["source_ids"]
            cards.append(dict(id=key, question=idea["problem"] + " " + idea["insight"], gap=idea["gap"],
                              importance=idea["why"], mechanism=idea["mechanism"], source_ids=ids,
                              quote=abstracts[ids[0]][:350], alternative="Pending competing explanation review.",
                              test="Pending experimental design.", consequence="Pending hypothesis review.",
                              feasibility="Pending feasibility review."))
            scores.append(dict(id=key, ranks=row["ranks"], rank_sum=sum(row["ranks"])))
        validate_cards({"cards": cards}, {k: {"text": v} for k, v in abstracts.items()})
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid ideate handoff") from exc
    for source in brief["sources"]:
        _retain(destination / source["path"], abstracts[source["id"]])
    target = destination / "brief.json"
    _retain(target, encoded(brief))
    choice = dict(selected=cards[order[0]]["id"], scores=scores, reason="Arena rank sum with seeded tie break.")
    return target, dict(cards=cards, proposals=proposals, arena=result, result=choice)
