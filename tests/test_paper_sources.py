"""Offline transport, metadata and article extraction checks."""

from io import BytesIO
import json
import subprocess
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from agentic_research import paper_sources as papers


PID = "2307.01234"
PAPER = {"id": PID, "url": "https://arxiv.org/abs/2307.01234v3"}
BODY = "An experiment comparing baseline and intervention. " * 30


def feed(*ids):
    entries = "".join(
        f"<entry><id>http://arxiv.org/abs/{pid}</id><title> A\npaper </title>"
        "<summary>Results &amp; limitations</summary></entry>" for pid in ids
    )
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode()


def test_keyword_search_preserves_version_and_deduplicates(monkeypatch):
    urls = []

    def get(url):
        urls.append(url)
        return feed(PID + "v3", PID + "v1", "2301.1342", "../other")

    monkeypatch.setattr(papers, "_get", get)
    found = papers.search("sparse autoencoder &max=25", 2)
    assert len(urls) == 1
    assert urls[0].startswith("https://export.arxiv.org/api/query?")
    assert parse_qs(urlsplit(urls[0]).query) == {
        "search_query": ["all:sparse AND all:autoencoder AND all:max AND all:25"],
        "max_results": ["2"], "sortBy": ["relevance"], "sortOrder": ["descending"],
    }
    assert found == [dict(PAPER, title="A paper", abstract="Results & limitations", index="arXiv"),
                     dict(id="2301.1342", title="A paper", abstract="Results & limitations",
                          url="https://arxiv.org/abs/2301.1342", index="arXiv")]


@pytest.mark.parametrize("first", [feed(), b"<broken", b"<!DOCTYPE feed>", None])
def test_fallback_ignores_untrusted_links(monkeypatch, first):
    urls = []

    def get(url):
        urls.append(url)
        if len(urls) == 1:
            if first is None:
                raise ValueError("upstream failure")
            return first
        item = dict(id=PID, title="Study", summary="A finding", url="https://example.org")
        return json.dumps([{"paper": dict(item, id="https://localhost")}, None,
                           {"paper": dict(item, title="\ud800")},
                           {"paper": dict(item, summary="X" * 64_001)}, {"paper": item}]).encode()

    monkeypatch.setattr(papers, "_get", get)
    assert papers.search("topic", 4) == [
        dict(id=PID, url="https://arxiv.org/abs/" + PID, title="Study", abstract="A finding",
             index="Hugging Face Papers")
    ]
    assert urls[1] == "https://huggingface.co/api/papers/search?q=topic&limit=4"


def test_resolve_only_requested_citations_in_original_order(monkeypatch):
    urls = []

    def get(url):
        urls.append(url)
        return feed("2301.1111v2", "2401.3456", PID)

    monkeypatch.setattr(papers, "_get", get)
    ids = [PID, "2101.2222", "2301.1111", PID]
    assert papers.resolve([]) == []
    assert [paper["id"] for paper in papers.resolve(ids)] == [PID, "2301.1111"]
    assert len(urls) == 1
    assert parse_qs(urlsplit(urls[0]).query)["id_list"] == [",".join(ids)]


def test_reject_invalid_requests_before_network(monkeypatch):
    monkeypatch.setattr(papers, "_get", lambda *_: pytest.fail("Unexpected request"))
    for query, limit in [("", 1), ("keyword", 21), ("keyword", True)]:
        with pytest.raises(ValueError):
            papers.search(query, limit)
    for bad in ["../", PID + "?q=1", "１２３４.１２３４", "https://example.org", None]:
        with pytest.raises(ValueError):
            papers.resolve([bad])
        with pytest.raises(ValueError):
            papers.read({"id": bad})
    for url in ["https://localhost", "https://arxiv.org/abs/2301.1111", PAPER["url"] + "/../"]:
        with pytest.raises(ValueError):
            papers.read(dict(PAPER, url=url))


def test_bound_transport_and_reject_redirects(monkeypatch):
    calls, waits = [], []
    monkeypatch.setattr(papers, "time", SimpleNamespace(sleep=waits.append, monotonic=lambda: 0))
    monkeypatch.setattr(papers, "_next_request", 0)

    def fake_open(request, timeout):
        calls.append((request.full_url, timeout))
        result = BytesIO(b"12345")
        result.status = 200
        result.length = 0
        return result

    def opener(handler):
        assert handler.redirect_request(None, None, 302, "", {}, "https://localhost") is None
        return SimpleNamespace(open=fake_open)

    monkeypatch.setattr(papers, "build_opener", opener)
    for url in ["http://arxiv.org/", "https://arxiv.org@localhost", "https://arxiv.org.example.com/"]:
        with pytest.raises(ValueError):
            papers._get(url)
    assert not calls
    assert papers._get(PAPER["url"], 5) == b"12345"
    with pytest.raises(ValueError, match="exceeded"):
        papers._get(PAPER["url"], 4)
    assert waits[1] >= 3 and all(0 < timeout <= 30 for _, timeout in calls)


def test_html_reads_body_and_appendix_follows_only_bibliography_ids(monkeypatch):
    urls = []

    def get(url, limit):
        urls.append(url)
        return f"""
        <nav>site</nav><article class="ltx_document">
        <section><h2>Methods</h2><p>{BODY}</p>
        <math alttext="x=y">noise</math><script>arXiv:2201.5555</script>
        <a href="https://arxiv.org/abs/2301.5555">not a citation</a></section>
        <section class="ltx_bibliography">
        <li><a href="http://arxiv.org/abs/2101.2234v4">Earlier work</a></li>
        <li>arXiv:2101.2234. arXiv: 2001.12345v2. arXiv:{PID}v2.</li>
        <li><a href="https://doi.org/10.48550/arXiv.2010.4567">Data</a></li>
        <li><a href="http://localhost">Other</a></li></section>
        <section class="ltx_appendix">Control results</section></article>
        <footer>contact</footer>""".encode()

    monkeypatch.setattr(papers, "_get", get)
    result = papers.read(PAPER)
    assert urls == [result["url"]] == ["https://arxiv.org/html/2307.01234v3"]
    assert result["references"] == ["2101.2234", "2001.12345", "2010.4567"]
    assert result["format"] == "html" and result["complete"]
    assert result["text"].startswith("Methods") and result["text"].endswith("Control results")
    assert "x=y" in result["text"]
    for omitted in ("noise", "site", "contact", "Earlier work", "2201.5555"):
        assert omitted not in result["text"]


@pytest.mark.parametrize("body,end", [(BODY, ""), ("X" * 100_001, "</article>")])
def test_html_partial_reads_are_labeled(monkeypatch, body, end):
    raw = f"<article><section>{body}</section>{end}".encode()
    monkeypatch.setattr(papers, "_get", lambda *_: raw)
    result = papers.read(PAPER)
    assert not result["complete"] and len(result["text"]) <= 100_000


def pdf_bytes(blank_page=False):
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=500, height=500)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })
    content = DecodedStreamObject()
    lines = [BODY, "References", "ArXiv, abs/2112.3456", "Appendix", "More controls"]
    commands = " ".join(f"({s}) Tj 0 -12 Td" for s in lines)
    content.set_data(f"BT /F1 10 Tf 10 300 Td {commands} ET".encode())
    page[NameObject("/Contents")] = content
    if blank_page:
        writer.add_blank_page(width=500, height=500)
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


def test_abstract_only_html_falls_back_to_real_pdf_extraction(monkeypatch):
    def get(url, limit):
        if "/html/" in url:
            return f"<article><section class='ltx_abstract'>{BODY}</section></article>".encode()
        return pdf_bytes()

    monkeypatch.setattr(papers, "_get", get)
    result = papers.read(PAPER)
    assert result["format"] == "pdf" and result["complete"]
    assert result["url"] == "https://arxiv.org/pdf/2307.01234v3"
    assert result["references"] == ["2112.3456"]
    assert result["text"].endswith("More controls") and "References" not in result["text"]


def test_pdf_with_unreadable_page_is_partial(monkeypatch):
    raw = pdf_bytes(blank_page=True)
    monkeypatch.setattr(papers, "_get", lambda *_: raw)
    result = papers.read(PAPER)
    assert not result["complete"] and "More controls" in result["text"]


def test_missing_text_and_timed_out_pdf_are_not_evidence(monkeypatch):
    monkeypatch.setattr(papers, "_get", lambda *_: b"<html>no full text</html>")
    with pytest.raises(ValueError):
        papers.read(PAPER)

    def timeout(*args, **kwargs):
        assert 0 < kwargs["timeout"] <= 30
        raise subprocess.TimeoutExpired("sensitive", 1)

    monkeypatch.setattr(papers, "_get", lambda *_: b"%PDF-1.5")
    monkeypatch.setattr(papers.subprocess, "run", timeout)
    with pytest.raises(ValueError, match="PDF extraction failed") as exc:
        papers.read(PAPER)
    assert "sensitive" not in str(exc.value)
