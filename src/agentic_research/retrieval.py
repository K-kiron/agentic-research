"""One explicit arXiv search producing a reusable local Study brief."""

from datetime import UTC, datetime
from http.client import HTTPException
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from .research_contracts import validate_brief


_ATOM = "{http://www.w3.org/2005/Atom}"
_MAX_BYTES = 1_048_576
_ARTICLE = re.compile(
    r"https?://arxiv\.org/abs/((?:[0-9]{4}\.[0-9]{4,5}|[a-zA-Z.-]+/[0-9]{7})(?:v[1-9][0-9]*)?)"
)


def _field(entry, name):
    value = " ".join(entry.findtext(_ATOM + name, "").split())
    if not value:
        raise ValueError(f"missing arXiv {name}")
    return value


def _parse(raw, today, limit):
    if len(raw) > _MAX_BYTES or b"<!DOCTYPE" in raw:
        raise ValueError("oversized or unsupported arXiv response")
    root = ET.fromstring(raw.decode("utf-8"))
    entries = root.findall(_ATOM + "entry")
    if root.tag != _ATOM + "feed" or len(entries) > limit:
        raise ValueError("unexpected arXiv feed")
    if not entries:
        raise ValueError("no arXiv results")
    sources, texts = [], {}
    for entry in entries:
        match = _ARTICLE.fullmatch(_field(entry, "id"))
        if not match:
            raise ValueError("arXiv returned an error or invalid paper ID")
        paper = match[1]
        sid = "arxiv_" + paper.replace(".", "_").replace("/", "_")
        path = f"{sid}.txt"
        authors = [_field(author, "name") for author in entry.findall(_ATOM + "author")]
        if not authors:
            raise ValueError("missing arXiv authors")
        published = datetime.fromisoformat(_field(entry, "published")).date().isoformat()
        updated = datetime.fromisoformat(_field(entry, "updated")).date().isoformat()
        if not published <= updated <= today:
            raise ValueError("inconsistent arXiv version dates")
        title = _field(entry, "title")
        texts[path] = (f"{title}\nAuthors: {', '.join(authors)}\narXiv:{paper} (updated {updated})\n\n"
                       f"Abstract: {_field(entry, 'summary')}\n")
        sources.append({"id": sid, "title": title, "url": f"https://arxiv.org/abs/{paper}",
                        "published": published, "accessed": today, "path": path})
    return sources, texts


def make_brief(directory: Path, topic: str, *, query: str, limit: int = 5) -> Path:
    """Fetch abstracts only. Only the query and result settings leave the machine."""
    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("a nonempty --topic is required")
    if not isinstance(query, str) or not query.strip() or len(query) > 1024:
        raise ValueError("--arxiv-query requires 1 to 1024 characters")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("--limit must be between 1 and 20")
    if directory.exists() or directory.is_symlink():
        raise ValueError("arXiv snapshot directory must be new")

    search = urlencode({"search_query": query, "start": 0, "max_results": limit,
                        "sortBy": "relevance", "sortOrder": "descending"})
    url = f"https://export.arxiv.org/api/query?{search}"
    request = Request(url, headers={"User-Agent": "agentic-research (https://github.com/K-kiron/agentic-research)",
                                    "Accept": "application/atom+xml"})
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(_MAX_BYTES + 1)
        today = datetime.now(UTC).date().isoformat()
        sources, texts = _parse(raw, today, limit)
        brief = validate_brief({"version": 1, "name": "arXiv abstract search", "topic": topic,
                                "as_of": today, "sources": sources, "budget": {"agent_calls": 6}})
    except (HTTPException, OSError, ValueError, ET.ParseError) as exc:
        raise ValueError(f"arXiv retrieval failed ({exc}). Adjust --arxiv-query or supply a local --brief.") from exc

    directory.mkdir(parents=True)
    for path, content in texts.items():
        (directory / path).write_text(content, encoding="utf-8", newline="\n")
    metadata = {"query": query, "request_url": url, "accessed": today, "scope": "metadata and abstracts"}
    (directory / "retrieval.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    target = directory / "brief.json"
    target.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target
