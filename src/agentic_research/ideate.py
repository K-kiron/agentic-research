"""Generate open-ended ideas and hand a blind panel's choice to a new Study as context."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .contracts import finite, text
from .core import _load, _lock
from .research_contracts import validate_brief
from .taste_arena import FIELDS, JURY_COMMIT, JURY_SHA256, run_arena
from .taste_budget import GENERATOR, Meter, encoded, fingerprint, read, save
from .taste_spark import UPSTREAM, generate_spark


def register_ideate(subparsers):
    run = subparsers.add_parser("ideate", help="generate three open-ended proposals and rank them in Paper Idea Arena")
    run.add_argument("--topic", required=True, help="direction, decision at stake and resource constraints")
    run.add_argument("--corpus", type=Path, required=True, help="local JSON with separate sources and four peers")
    run.add_argument("--jury", type=Path, required=True, help=f"trusted Arena scripts/jury.py at {JURY_COMMIT}")
    run.add_argument("--directory", type=Path, required=True, help="new directory or same inputs to resume")
    run.add_argument("--allow-api", action="store_true", help="send topic and literature to the OpenAI API")
    run.add_argument("--project-budget", type=Path, help="also charge an existing workspace ledger")
    run.add_argument("--max-usd", type=float, required=True, help="cumulative USD ceiling for this ideate directory")
    run.add_argument("--use-env-proxy", action="store_true", help="use HTTPS_PROXY for HTTPS chat via CONNECT")


def _brief(topic, papers, as_of):
    sources = [{"id": s["id"], "title": s["title"], "url": s["url"], "published": None,
                "accessed": as_of, "path": f"summaries/{s['id']}.txt"} for s in papers]
    return validate_brief({"name": "Open-ended proposal screening", "version": 1, "as_of": as_of,
                           "topic": topic, "sources": sources, "budget": {"agent_calls": 6}})


def _corpus(path, as_of):
    bundle = _load(path)
    if not isinstance(bundle, dict) or not isinstance(bundle.get("sources"), list) or not bundle["sources"]:
        raise ValueError("Provide at least one generation source")
    sources, peers = bundle["sources"], bundle.get("peers")
    if not isinstance(peers, list) or len(peers) != 4:
        raise ValueError("Provide exactly four separate Arena peers")
    papers = sources + peers
    for row in papers:
        if not isinstance(row, dict) or type(row.get("year")) is not int or not 1900 <= row["year"] <= 2100:
            raise ValueError("Provide a year from 1900 through 2100 for each paper")
        for field in ("id", "title", "url", "abstract", "venue"):
            text(row.get(field), field)
        if row.get("proof", row["url"]) != row["url"]:
            raise ValueError("Use the same official paper URL for proof and url")
    # Validate every identifier and URL before constructing any local paths or spending tokens.
    _brief("Validate corpus", papers, as_of)
    urls = [urlsplit(row["url"]) for row in papers]
    if (len({(u.hostname, u.path.rstrip("/"), u.query) for u in urls}) != len(papers)
            or any(len({" ".join(p[k].casefold().split()) for p in papers}) != len(papers)
                   for k in ("title", "abstract"))):
        raise ValueError("Use distinct papers in sources and peers")
    flags = {"verified_main", "verified_published"}
    flag = "verified_main" if "verified_main" in peers[0] else "verified_published"
    for peer in peers:
        text(peer.get("match"), "peer match")
        aliases = peer.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(s, str) or not s.strip() for s in aliases):
            raise ValueError("Peer aliases must be a list of nonempty strings")
        if flags.intersection(peer) != {flag} or peer[flag] is not True or "proof" not in peer:
            raise ValueError("Provide four verified peers of one publication type with official proof URLs")
    common = ("id", "title", "venue", "year", "abstract", "url")
    public_fields = (*common, "proof", "match", "aliases", flag)
    return ([{k: s[k] for k in common} for s in sources],
            [{k: p[k] for k in public_fields if k in p} for p in peers])


def _retain(path, content):
    """Never silently overwrite a changed input, report or source copy."""
    data = content.encode("utf-8")
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Changed ideate input or artifact at {path.name}. Use a new directory.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(data)
    Path(out.name).replace(path)


def _proposals(root, packet, ask):
    path = root / "proposals.json"
    if path.exists():
        record = read(path)
        if not isinstance(record, dict) or record.get("hash") != fingerprint(record.get("cards")):
            raise ValueError("Changed proposals.json")
        cards = record["cards"]
    else:
        cards = generate_spark(packet, ask)
        save(path, {"hash": fingerprint(cards), "cards": cards})
    allowed = {s["id"] for s in packet["sources"]}
    if len(cards) != 3 or any(not c["source_ids"] or not set(c["source_ids"]) <= allowed for c in cards):
        raise ValueError("Proposals must cite only generation sources")
    return cards


def _markdown(value):
    return re.sub(r"([\\`*_\[\]<>!#|])", r"\\\1", " ".join(value.split()))


def _handoff(root, topic, sources, cards, result, as_of):
    index = result["rank_order"][0]
    winner = cards[index]
    by_id = {s["id"]: s for s in sources}
    cited = [by_id[sid] for sid in winner["source_ids"]]
    note = ("These sources are paraphrased summaries. Any exact text matches refer to these summaries. "
            "Verify quotations against the original papers.")
    context = [topic, "Untested idea for independent question screening.", *[winner[k] for k in FIELDS], note]
    brief = _brief("\n".join(context), cited, as_of)
    lines = [f"# Selected research idea · {winner['protocol_id']}", "", _markdown(topic), "",
             "This proposal is untested. A new Study screens its own research question.", ""]
    for key in FIELDS:
        lines.extend([f"## {key.capitalize()}", "", _markdown(winner[key]), ""])
    lines.extend(["## Blind comparison", "",
                  "Each proposal faced the same four peers. Lower ranks are better.", "",
                  "| Route | Three ranks | Mean rank |", "| --- | --- | ---: |"])
    for i in result["rank_order"]:
        row = result["rows"][i]
        ranks = ", ".join(map(str, row["ranks"]))
        lines.append(f"| {cards[i]['protocol_id']} | {ranks} | {row['mean_rank']:.2f} |")
    lines.extend(["", "The lowest rank sum wins. A seeded shuffle breaks exact ties.",
                  "See [votes and reasons](arena/result.json) and [original proposals](proposals.json).",
                  "", "## Cited generation sources", "", note, ""])
    for paper, info in zip(cited, brief["sources"], strict=True):
        _retain(root / info["path"], note + "\n\n" + paper["abstract"] + "\n")
        lines.append(f"- [{paper['id']}]({info['path']}) · {_markdown(paper['title'])} ({paper['year']})")
    _retain(root / "winner.md", "\n".join(lines) + "\n")
    _retain(root / "brief.json", encoded(brief))
    return winner["protocol_id"]


def handle_ideate(args):
    if not args.allow_api:
        raise ValueError("ideate sends corpus material and topic to OpenAI. Pass --allow-api to proceed")
    if not finite(args.max_usd) or not finite(args.max_usd * 1e6) or args.max_usd <= 0:
        raise ValueError("Provide a finite positive --max-usd")
    if sha256(args.jury.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != JURY_SHA256:
        raise ValueError(f"Expected trusted Paper Idea Arena scripts/jury.py at commit {JURY_COMMIT}")
    topic = text(args.topic, "topic").strip()
    root = args.directory
    if root.is_symlink():
        raise ValueError("Choose a dedicated ideate directory")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest = root / "input.json"
    if not manifest.exists() and any(p.name != "run.lock" for p in root.iterdir()):
        raise ValueError("Choose an empty directory or an existing ideate run")
    if any(p.is_symlink() for p in root.iterdir()):
        raise ValueError("Refusing symlinks in the ideate directory")
    with _lock(root):
        as_of = datetime.now(timezone.utc).date().isoformat()
        if manifest.exists():
            previous = read(manifest)
            if not isinstance(previous, dict) or "as_of" not in previous:
                raise ValueError("Expected an existing ideate run")
            as_of = previous["as_of"]
        sources, peers = _corpus(args.corpus, as_of)
        packet = {"topic": topic, "open_ended": True,
                  "domain": "computational research",
                  "objective": "Identify a consequential, falsifiable question and an informative comparison.",
                  "sources": [{k: row[k] for k in ("id", "title", "venue", "year", "abstract")} for row in sources]}
        seed = 42
        _retain(manifest, encoded({"version": 1, "as_of": as_of, "packet": packet, "peers": peers,
                                   "sources": sources, "seed": seed, "model": GENERATOR,
                                   "jury_sha256": JURY_SHA256, "spark_upstream": UPSTREAM}))
        from .budget import Budget
        shared = {"project_budget": Budget.open(args.project_budget)} if args.project_budget else {}
        meter = Meter(root, args.max_usd, use_proxy=args.use_env_proxy, workers=6, **shared)

        def ask(tag, instruction, data):
            if not os.environ.get("OPENAI_API_KEY"):
                raise ValueError("Set OPENAI_API_KEY in the process environment")
            # Preserve request bytes on restart when a previous answer feeds another stage.
            return json.loads(encoded(meter.call("ideate", tag, instruction, data)))

        cards = _proposals(root, packet, ask)
        result = run_arena(cards, peers, ask, root / "arena", args.jury,
                           seed=seed, judge_model=GENERATOR, judge_family="openai")
        selected = _handoff(root, topic, sources, cards, result, as_of)
        print(json.dumps({"status": "complete", "selected": selected, "winner": str(root / "winner.md"),
                          "brief": str(root / "brief.json"), "metered_usd": sum(meter.spent.values()) / 1e6}))
    return 0
