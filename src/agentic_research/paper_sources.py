"""Bounded public literature access for the topic-only workspace.

Search by words or look up explicit arXiv identifiers. Never follow links from
a paper or a model. Only the identifier is used to construct a new request.
"""

from html.parser import HTMLParser
from http.client import HTTPException
from io import BytesIO
import json
import os
import re
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET


_ID = r"[0-9]{4}\.[0-9]{4,5}"
_VERSION = r"(?:v[1-9][0-9]{0,3})?"
_ATOM = "{http://www.w3.org/2005/Atom}"
_META = "https://export.arxiv.org/api/query?"
_ABS = "https://arxiv.org/abs/"
_HUB = "https://huggingface.co/api/papers/search?"
_HOSTS = {"arxiv.org", "export.arxiv.org", "huggingface.co"}
_CITATION = re.compile(
    r"(?:\barxiv\s*:\s*|\barxiv,\s*abs/|\barxiv\.org/(?:abs|pdf|html)/|\b10\.48550/arxiv\.)"
    rf"({_ID}){_VERSION}\b", re.I
)
_MAX_TEXT = 100_000
_BAD_TEXT = re.compile(r"[\x00-\x08\x0e-\x1f\ud800-\udfff]")
_LOCK = threading.Lock()
_next_request = 0.0


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _get(url, limit=2_000_000):
    """One connection, including a gap of at least three seconds between starts."""
    global _next_request
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in _HOSTS:
        raise ValueError("Unsupported literature endpoint")
    agent = "agentic-research (https://github.com/K-kiron/agentic-research)"
    request = Request(url, headers={"User-Agent": agent})
    with _LOCK:
        time.sleep(max(0.0, _next_request - time.monotonic()))
        _next_request = time.monotonic() + 3.1
        deadline = time.monotonic() + 25
        try:
            with build_opener(_NoRedirect()).open(request, timeout=12) as response:
                if response.status != 200:
                    raise ValueError("Incomplete response")
                data = bytearray()
                while len(data) <= limit and time.monotonic() < deadline:
                    chunk = response.read1(min(65536, limit + 1 - len(data)))
                    if not chunk:
                        if response.length:
                            raise ValueError("Incomplete response")
                        return bytes(data)
                    data.extend(chunk)
        except (HTTPException, OSError, ValueError):
            raise ValueError("Literature service unavailable") from None
    raise ValueError("Literature response exceeded limits")


def _paper(identifier, title, abstract, index):
    if not isinstance(identifier, str) or not re.fullmatch(_ID + _VERSION, identifier):
        return None
    if not all(isinstance(v, str) and len(v) <= 64_000 and v.strip() and not _BAD_TEXT.search(v)
               for v in (title, abstract)):
        return None
    return dict(id=identifier.split("v")[0], title=" ".join(title.split())[:500],
                abstract=" ".join(abstract.split())[:4000], url=_ABS + identifier, index=index)


def _atom(params):
    raw = _get(_META + urlencode(params))
    if b"<!DOCTYPE" in raw:
        raise ValueError("Unsupported Atom feed")
    try:
        root = ET.fromstring(raw.decode("utf-8"))
    except ET.ParseError:
        raise ValueError("Invalid Atom feed") from None
    if root.tag != _ATOM + "feed":
        raise ValueError("Invalid Atom feed")
    results = {}
    for entry in root.findall(_ATOM + "entry"):
        match = re.fullmatch(r"https?://arxiv\.org/abs/(.+)", entry.findtext(_ATOM + "id", "").strip())
        if not match:
            continue
        paper = _paper(match[1], entry.findtext(_ATOM + "title"), entry.findtext(_ATOM + "summary"), "arXiv")
        if paper:
            results.setdefault(paper["id"], paper)
    return results


def search(query: str, limit: int) -> list[dict]:
    """Search plain keywords on arXiv, falling back to Hugging Face Papers."""
    if not isinstance(query, str) or len(query) > 1024 or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Expected a short query and a result count from 1 to 20")
    terms = re.findall(r"\w+(?:[-.]\w+)*", query)
    if not terms:
        raise ValueError("Search requires keywords")
    try:
        papers = _atom(dict(search_query=" AND ".join("all:" + t for t in terms),
                            max_results=limit, sortBy="relevance", sortOrder="descending"))
        if papers:
            return list(papers.values())[:limit]
    except ValueError:
        pass
    try:
        rows = json.loads(_get(_HUB + urlencode({"q": query, "limit": limit})))
    except (ValueError, RecursionError):
        raise ValueError("Paper search unavailable") from None
    if not isinstance(rows, list):
        raise ValueError("Invalid paper search response")
    papers = {}
    for row in rows:
        item = row.get("paper") if isinstance(row, dict) else None
        if not isinstance(item, dict):
            continue
        paper = _paper(item.get("id"), item.get("title"), item.get("summary"), "Hugging Face Papers")
        if paper:
            papers.setdefault(paper["id"], paper)
    return list(papers.values())[:limit]


def resolve(ids: list[str]) -> list[dict]:
    """Look up cited titles in a single batch, preserving order and dropping misses."""
    if len(ids) > 120 or not all(isinstance(i, str) and re.fullmatch(_ID, i) for i in ids):
        raise ValueError("Expected at most 120 arXiv IDs")
    if not ids:
        return []
    papers = _atom(dict(id_list=",".join(ids), max_results=len(ids)))
    return [papers[i] for i in dict.fromkeys(ids) if i in papers]


class _Article(HTMLParser):
    """Separate arXiv's LaTeXML narrative and appendices from the bibliography."""

    def __init__(self):
        super().__init__()
        self.body = []
        self.bib = []
        self.active = self.ended = False
        self.section = None
        self.skip = None
        self.bib_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "article" and not self.ended:
            self.active = True
        if not self.active or self.skip:
            return
        attributes = dict(attrs)
        if tag in ("nav", "script", "style", "svg", "math"):
            if tag == "math":
                self.handle_data(attributes.get("alttext") or " ")
            self.skip = tag
            return
        if tag == "section":
            classes = (attributes.get("class") or "").split()
            if self.bib_depth or "ltx_bibliography" in classes:
                self.bib_depth += 1
            elif self.section is None and "ltx_abstract" not in classes:
                self.section = len(self.body)
        if self.bib_depth and tag == "a":
            self.bib.append(" " + (attributes.get("href") or "") + " ")
        if tag in ("section", "div", "p", "li", "br", "h1", "h2", "h3", "h4", "tr", "figcaption"):
            self.handle_data("\n")
        if tag in ("td", "th"):
            self.handle_data(" ")

    def handle_data(self, data):
        if self.active and not self.skip:
            (self.bib if self.bib_depth else self.body).append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip == tag:
                self.skip = None
        elif tag == "article" and self.active:
            self.active = False
            self.ended = True
        elif tag == "section" and self.bib_depth:
            self.bib_depth -= 1


def _html(raw):
    article = _Article()
    try:
        article.feed(raw.decode("utf-8"))
        article.close()
    except (ValueError, AssertionError):
        raise ValueError("Unreadable arXiv HTML") from None
    if article.section is None or len("".join(article.body[article.section:]).strip()) < 500:
        raise ValueError("No article body in arXiv HTML")
    return "".join(article.body), "".join(article.bib), article.ended and not article.bib_depth


def _pdf_pages(raw):
    """Extract text in a short-lived process. Limit pages and output as well as input."""
    from pypdf import PdfReader

    document = PdfReader(BytesIO(raw))
    pages = []
    size = 0
    declared_pages = int(document.root_object["/Pages"]["/Count"])
    complete = raw.rstrip().endswith(b"%%EOF")
    for i, page in enumerate(document.pages):
        if i >= 80 or size >= 250_000:
            complete = False
            break
        text = page.extract_text()
        if not text.strip() or len(text) > 250_000 - size:
            complete = False
        pages.append(text[:250_000 - size])
        size += len(text)
    return "\n".join(pages), complete and len(pages) == declared_pages


def _pdf(raw):
    if not raw.startswith(b"%PDF-"):
        raise ValueError("Missing PDF")
    try:
        result = subprocess.run(
            [sys.executable, "-I", __file__], input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=20, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "TEMP", "TMP", "TMPDIR"}},
        )
        text, complete = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("PDF extraction failed or pypdf is not installed") from None
    heading = re.search(r"(?im)^[ \t]*(?:[0-9]+\.? )?(?:r[ \t]*eferences|bibliography)[ \t]*$", text)
    if not heading:
        return text, "", complete
    bib = text[heading.end():]
    appendix = re.search(
        r"(?m)^[ \t]*(?:[0-9]+\.? )?(?:(?i:a[ \t]*ppendi(?:x|ces)\b|supplementary material\b)|A\.? [A-Z])",
        bib,
    )
    if appendix:
        return text[:heading.start()] + bib[appendix.start():], bib[:appendix.start()], complete
    # Retain the tail when the end of the references is ambiguous.
    return text, bib, complete


def read(paper: dict) -> dict:
    """Extract article text and explicit arXiv citations, preferring HTML over PDF.

    Complete means all extracted body text is available within the size limits.
    Neither extractor reads image pixels. Citations always use unversioned IDs.
    """
    pid = paper.get("id") if isinstance(paper, dict) else None
    if not isinstance(pid, str) or not re.fullmatch(_ID, pid):
        raise ValueError("Invalid arXiv ID")
    url = paper.get("url", _ABS + pid)
    if not isinstance(url, str) or not re.fullmatch(re.escape(_ABS + pid) + _VERSION, url):
        raise ValueError("Unrecognized or mismatched paper URL")
    identifier = url.removeprefix(_ABS)
    for kind, extract, limit in (("html", _html, 8_000_000), ("pdf", _pdf, 16_000_000)):
        location = f"https://arxiv.org/{kind}/{identifier}"
        try:
            body, bib, complete = extract(_get(location, limit))
        except ValueError:
            if kind == "pdf":
                raise
            continue
        if _BAD_TEXT.search(body) or "\ufffd" in body:
            complete = False
            body = _BAD_TEXT.sub("\ufffd", body)
        text = "\n".join(" ".join(line.split()) for line in body.splitlines() if line.strip())
        if len(text) >= 1000:
            ids = dict.fromkeys(i for i in _CITATION.findall(bib) if i != pid)
            return dict(text=text[:_MAX_TEXT], references=list(ids)[:120], format=kind,
                        complete=complete and len(text) <= _MAX_TEXT, url=location)
    raise ValueError("No usable article body")


if __name__ == "__main__":
    sys.stdout.buffer.write(json.dumps(_pdf_pages(sys.stdin.buffer.read(16_000_001))).encode())
