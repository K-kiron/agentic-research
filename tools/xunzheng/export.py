"""Build the viewer's trial data from verified records, without editorial annotations."""

import json
import re
from collections import defaultdict
from statistics import mean
from urllib.parse import urlsplit

from evidence import FIELDS, check, digest, fingerprint, run_cli, story

DOMAINS = {
    "label_noise": "标签噪声", "imbalance": "类别不平衡", "calibration": "概率校准",
    "missing": "缺失值", "feature": "特征选择", "active": "主动学习",
}
DATASETS = {"breast_cancer": "乳腺", "digits": "数字", "open": "开放"}
STAGES = {
    "plain_generate": ("普通生成", "cards"),
    "spark_map": ("梳理背景文献", "papers"),
    "spark_diagnose": ("识别研究缺口", "gaps"),
    "spark_select_draft": ("选择思路并拟定草案", "drafts"),
    "spark_overlap": ("对照文献检查重合", "checks"),
    "spark_audit": ("审查方法与可证伪性", "reviews"),
    "spark_revise": ("修订三份提案", "cards"),
    "spark_recheck": ("复核修订稿", "checks"),
    "spark_recheck_final": ("修复后复核", "checks"),
    "spark_recheck_clean": ("再次核查提案", "checks"),
    "spark_recheck_protocol": ("复核实验协议", "checks"),
    "spark_repair_protocol": ("修正协议冲突", "cards"),
    **{f"spark_repair{s}": (f"第 {i} 轮修复", "cards")
       for i, s in enumerate(("", "_2", "_3", "_4"), 1)},
    **{f"spark_recheck_{i}": (f"第 {i} 轮修复后复核", "checks") for i in range(2, 5)},
}
# Unknown keys must be reviewed explicitly before they can enter the output.
ALLOWED = set(FIELDS) | set((
    "cards papers gaps drafts checks reviews finding patterns relevance residue "
    "source_id source_ids alternative bottleneck stakes claim falsifier naive pattern "
    "protocol_id reason tactic delta matches S1 S2 S3 S4 change fit method naive_check status"
).split())


def check_fields(value):
    if isinstance(value, dict):
        check(set(value) <= ALLOWED, "unexpected response field", set(value) - ALLOWED)
        for item in value.values():
            check_fields(item)
    elif isinstance(value, list):
        for item in value:
            check_fields(item)
    else:
        check(isinstance(value, (str, int, float, bool)) or value is None, "unexpected field")


def label(i):
    return ("P" if i < 3 else "S") + str(i % 3 + 1)


def stages(ev):
    """Keep the successful ledger order and collapse formatting retries in the stage view."""
    found, ledger = defaultdict(dict), defaultdict(list)
    for n, event in enumerate((v for v in ev.usage if v["status"] == "ok"), 1):
        case, tag = event["case"], event["tag"]
        ledger[case].append(dict(seq=n, tag=tag, model=event["model"],
                                 inputTokens=event["prompt_tokens"], outputTokens=event["completion_tokens"]))
        if tag.startswith(("plain_", "spark_")):
            stage = re.sub(r"_(?:fix|length)\d+$", "", tag)
            check(stage in STAGES, case, tag)
            found[case][stage] = (tag, ev.answer(case, tag))
    return found, ledger


def process(ev, row, entries, family, offset):
    result, final_cards = [], None
    for stage, (tag, answer) in entries.items():
        if not stage.startswith(family + "_"):
            continue
        title, key = STAGES[stage]
        check(set(answer) == {key}, row["id"], stage)
        check_fields(answer)
        if key == "cards":
            final_cards = answer[key]
        result.append(dict(label=title, tag=tag, content=json.dumps(answer, ensure_ascii=False, indent=2)))
    frozen = ev.case_file(row["id"], family + ".json")
    check(fingerprint(frozen["value"]) == frozen["hash"] and
          final_cards == frozen["value"] == row["proposals"][offset:offset + 3], row["id"], family)
    return result


def direct_why(ev, row, half):
    case, tag = row["id"], f"direct_{3 * half}_0"
    answer = ev.answer(case, tag)
    inputs = ev.inputs(case, tag)["cards"]
    order = row["rankings"]["direct"][half]
    mapping = dict(zip(answer["ranking"], order, strict=True))
    check(sorted(mapping) == list("ABC") and answer["why"] and
          all(inputs[key] == story(row["proposals"][i]) for key, i in mapping.items()), "direct", case, half)
    return dict(why=answer["why"], map={key: label(mapping[key]) for key in "ABC"})


def check_reviews(ev, row):
    case = row["id"]
    check(len(row["reviews"]) == 4, "review count", case)
    for n, rev in enumerate(row["reviews"]):
        tag = f"review_{n // 2}_{n % 2}_0"
        inputs, ans = ev.inputs(case, tag)["cards"], ev.answer(case, tag)
        check(sorted(rev["order"]) == list(range(6)) and ans["caveats"] == rev["caveats"]
              and ev.calls[case, tag]["request"]["model"] == rev["model"], "review", case, n)
        for letter, i in zip("ABCDEF", rev["order"], strict=True):
            check(inputs[letter] == story(row["proposals"][i]) and ans["scores"][letter] == rev["scores"][i],
                  "review mapping", case, n, i)


def ballot(ev, case, index, number, positions, deck, panel):
    prefix = f"arena/panel-{index}/{number}-idea"
    packet = ev.case_file(case, prefix + ".json")
    vote = ev.case_file(case, prefix + ".vote.json")
    tag = f"arena_{index}_judge_{number}"
    prompt = ev.calls[case, tag]["request"]["system"].split("Current packet:", 1)[1].lstrip()
    check(json.JSONDecoder().raw_decode(prompt)[0] == packet and packet["ticket"] == vote["ticket"],
          "jury packet", case, index, number)
    check(sorted(positions) == list(range(5)) and sorted(vote["order"]) == list("ABCDE"),
          "permutations", case, index)
    slots = dict(zip("ABCDE", positions, strict=True))
    check(packet["cards"] == {key: deck[i]["text"] for key, i in slots.items()}, "jury cards", case)
    accepted = tag + "_format" if (case, tag + "_format") in ev.calls else tag
    check(ev.answer(case, accepted) == {k: v for k, v in vote.items() if k != "judge"}, "vote", case, tag)
    letter = "ABCDE"[positions.index(0)]
    sequence = [label(index) if slots[key] == 0 else f"R{slots[key]}" for key in vote["order"]]
    rank = 1 + vote["order"].index(letter)
    reason = vote["reasons"][letter]
    check(rank == panel["ranks"][number - 1] and reason == panel["reasons"][number - 1],
          "panel", case, index, number)
    return dict(letter=letter, order=vote["order"], sequence=sequence, rank=rank, reason=reason,
                reasons=[vote["reasons"][key] for key in vote["order"]])


def measured(row, protocol):
    if row["open_ended"]:
        return None, None
    final = row["final"]
    score = final["scores"][protocol]
    gaps = [score - v for k, v in final["scores"].items() if k != protocol]
    check(len(gaps) == 5, "registered alternatives", row["id"])
    percentile = sum(20 if d > 1e-12 else 10 if abs(d) <= 1e-12 else 0 for d in gaps)
    return percentile, 100 * (score - final["baseline"])


def export_cards(ev, row):
    case = row["id"]
    drafts = ev.case_file(case, "arena/drafts.json")
    slots = {i: k for k, i in drafts["private_mapping"].items()}
    meta = ev.case_file(case, "arena/decks.json")
    attempt = meta["attempt"]
    audit = ev.case_file(case, f"arena/audit-{attempt}.json")
    pre = ev.inputs(case, f"arena_audit_{attempt}")["cards"]
    editor = ev.answer(case, f"arena_edit_{attempt}")["cards"]
    originals = [story(p) for p in row["proposals"]]
    check(originals == ev.case_file(case, "arena/manifest.json")["candidates"], "arena candidates", case)
    check(audit["audit"] == ev.answer(case, f"arena_audit_{attempt}"), "audit", case)
    check(sorted(slots) == list(range(10)), "anonymous slots", case)
    cards, references = [], None
    for i, prop in enumerate(row["proposals"]):
        panel = row["arena"][i]
        private = ev.case_file(case, f"arena/panel-{i}/private.json")
        path = f"{case}/arena/deck-{attempt}-{i}.json"
        check(digest(ev.files[path]) == meta["digests"][i] and ev.read(path) == private["deck"], "deck", case, i)
        deck = private["deck"]["cards"]
        check(panel["index"] == i and deck[0]["role"] == "candidate" and
              deck[0]["source"] == f"proposal list, index {i}", "candidate", case, i)
        if i == 0:
            references = deck[1:]
        check(deck[1:] == references and len(private["orders"]) == 3, "references", case, i)
        for j, item in enumerate(deck):
            slot = slots[i if j == 0 else j + 5]
            check(item["text"] == audit["cards"][slot], "edited text", case, slot)
        slot = slots[i]
        variants = {f: editor[slot][f] for f in FIELDS}
        check(all(len(variants[f]) == 2 and pre[slot][f] in variants[f] for f in FIELDS), "variants", case)
        fixes = audit["audit"]["fixes"].get(slot, {})
        ratings = [rev["scores"][i] for rev in row["reviews"]]
        # Scores are indexed by candidate. Caveats are keyed by the letters shown to each reviewer.
        caveats = [rev["caveats"]["ABCDEF"[rev["order"].index(i)]] for rev in row["reviews"]]
        protocol = prop["protocol_id"]
        percent, delta = measured(row, protocol)
        votes = [ballot(ev, case, i, n, order, deck, panel)
                 for n, order in enumerate(private["orders"], 1)]
        cards.append(dict(
            index=i, label=label(i), protocol=protocol, original=originals[i],
            draft=drafts["cards"][slot], pre=pre[slot], post={**pre[slot], **fixes},
            final=deck[0]["text"], fixes=fixes, score=mean(v for scores in ratings for v in scores),
            level=None, note=None, rank=panel["ranks"], reasons=panel["reasons"],
            percent=percent, delta=delta, arms="".join(a for a, ix in row["choices"].items() if ix == i),
            direct=1 + row["rankings"]["direct"][i // 3].index(i),
            arank=1 + row["rankings"]["arena"][i // 3].index(i), review=ratings,
            model=[mean(ratings[j] + ratings[j + 1]) for j in (0, 2)], variants=variants,
            caveats=caveats, votes=votes,
        ))
    return cards, references


def paper(p):
    check(urlsplit(p["url"]).scheme in {"http", "https"} and p["title"] and p["abstract"], "paper")
    return dict(title=p["title"], url=p["url"], summary=p["abstract"])


def export_case(ev, q, row, entries, ledger):
    case, domain = row["id"], row["domain"]
    name = DOMAINS[domain] + " · " + DATASETS[case.removeprefix(domain + "_")]
    packet = ev.case_file(case, "input.json")
    check_reviews(ev, row)
    cards, references = export_cards(ev, row)
    refs = [paper(p) for p in packet["packet"]["sources"]]
    protocols = {p["id"]: p["description"] for p in packet["packet"]["protocols"]}
    if not row["open_ended"]:
        check(set(protocols) == set(row["final"]["scores"]), "protocol coverage", case)
    papers = {p["url"]: p for p in packet["peers"]}
    peers = []
    for p in references:
        source = papers[p["proof"]]
        check(source["title"] == p["title"] and p["role"] == "reference", "peer", case)
        peers.append(dict(**paper(source), text=story(p["text"])))
    check(len(peers) == len(refs) == 4 and len({p["url"] for p in peers + refs}) == 8, case)
    return dict(
        q=q, id=case, name=name, topic=packet["packet"]["topic"], comment=None, cards=cards,
        choices=row["choices"], rankings=row["rankings"], refs=refs, peers=peers, protocols=protocols,
        final=row.get("final"), pilot=row.get("pilot"), directWhy=[direct_why(ev, row, h) for h in range(2)],
        spark=process(ev, row, entries, "spark", 3), plain=process(ev, row, entries, "plain", 0),
        ledger=ledger,
    )


def build_data(ev, output_directory=None):
    histories, ledger = stages(ev)
    trials = [export_case(ev, q, r, histories[r["id"]], ledger[r["id"]]) for q, r in enumerate(ev.rows, 1)]
    check(all(bool(t["final"]) == bool(t["pilot"]) == (t["q"] <= 12) and len(t["cards"]) == 6
              and len(t["spark"]) >= 7 and len(t["plain"]) == 1 for t in trials), "case data")
    return trials


if __name__ == "__main__":
    run_cli("data.js", "TRIALS", build_data)
