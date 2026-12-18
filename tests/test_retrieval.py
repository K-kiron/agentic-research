from datetime import UTC, datetime
from io import BytesIO
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from agentic_research import retrieval
from agentic_research.study import Study


ENTRY = """<entry>
<id>http://arxiv.org/abs/2101.00001v2</id>
<title>Choosing an
experiment</title>
<author><name>First</name></author><author><name>Next</name></author>
<published>2021-01-01T11:00:00Z</published><updated>2021-02-03T01:00:00Z</updated>
<summary>Testing &amp; comparison.</summary>
</entry>"""


def feed(entries):
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode()


def test_make_brief_compatible_with_study(monkeypatch, tmp_path):
    calls = []
    query = 'ti:"research taste" OR abs:"A & B"'

    def fetch(request, timeout):
        calls.append(request.full_url)
        assert timeout > 0
        return BytesIO(feed(ENTRY + ENTRY.replace("2101.00001v2", "hep-ex/0307015")))

    monkeypatch.setattr(retrieval, "urlopen", fetch)
    snapshot = tmp_path / "abstracts"
    path = retrieval.make_brief(snapshot, "private topic", query=query, limit=2)
    assert len(calls) == 1 and calls[0].startswith("https://export.arxiv.org/api/query?")
    assert "private" not in calls[0]
    assert parse_qs(urlsplit(calls[0]).query) == {"search_query": [query], "max_results": ["2"],
                                                  "sortBy": ["relevance"], "sortOrder": ["descending"],
                                                  "start": ["0"]}
    assert json.loads((snapshot / "retrieval.json").read_text())["request_url"] == calls[0]
    brief = json.loads(path.read_text())
    assert brief["as_of"] == datetime.now(UTC).date().isoformat()
    assert brief["budget"] == {"agent_calls": 6}
    assert brief["sources"][0]["url"] == "https://arxiv.org/abs/2101.00001v2"
    assert brief["sources"][0]["title"] == "Choosing an experiment"
    assert brief["sources"][1]["id"] == "arxiv_hep-ex_0307015"
    study = Study.create(path, tmp_path / "study")
    assert study.audit()["ok"]
    text = (study.directory / "sources/arxiv_2101_00001v2.txt").read_text()
    assert "First, Next" in text and "Testing & comparison." in text and "2021-02-03" in text


@pytest.mark.parametrize("body", [
    b"broken xml", b"x" * (1_048_576 + 1), feed(""), feed(ENTRY * 2),
    feed(ENTRY.replace("arxiv.org/abs/", "example.com/abs/")),
    feed(ENTRY.replace("2021-02-03", "2020-02-03")), feed(ENTRY.replace("First", "")),
    feed(ENTRY.replace("Testing &amp; comparison.", "")),
    feed("<entry><id>http://arxiv.org/api/errors#bad_query</id></entry>"),
])
def test_bad_response_does_not_create_brief(body, tmp_path, monkeypatch):
    monkeypatch.setattr(retrieval, "urlopen", lambda *a, **k: BytesIO(body))
    with pytest.raises(ValueError, match="--brief"):
        retrieval.make_brief(tmp_path / "source", "Topic", query="all:test")
    assert not (tmp_path / "source").exists()


def test_no_retries_or_clobber(tmp_path, monkeypatch):
    calls = []

    def timeout(*a, **k):
        calls.append(True)
        raise TimeoutError("timed out")

    monkeypatch.setattr(retrieval, "urlopen", timeout)
    for query, limit in [(" ", 5), ("test", 21), ("test", 0), ("test", True)]:
        with pytest.raises(ValueError):
            retrieval.make_brief(tmp_path / "new", "Topic", query=query, limit=limit)
    with pytest.raises(ValueError, match="must be new"):
        retrieval.make_brief(tmp_path, "Topic", query="test")
    assert not calls
    with pytest.raises(ValueError, match="--brief"):
        retrieval.make_brief(tmp_path / "new", "Topic", query="test")
    assert calls == [True]
