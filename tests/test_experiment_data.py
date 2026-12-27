"""Small synthetic byte streams exercise the cache and split contracts offline."""

from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from urllib.request import Request

import pytest

from agentic_research import experiment_data as data


class Reply(BytesIO):
    status = 200


@pytest.fixture
def server(monkeypatch):
    manifest = data.catalog()
    files = {}
    for resources in manifest.values():
        for name, item in resources.items():
            for file in item["files"]:
                if name == "iris":
                    content = b"1,A\n2,B\n\n1,A\n3,C\n4,D\n"
                elif name == "shakespeare":
                    content = ("".join(c * 768 for c in "abcde") + "tail").encode()
                else:
                    content = file["name"].encode()
                file.update(bytes=len(content), sha256=sha256(content).hexdigest())
                files[file["url"]] = content
    monkeypatch.setattr(data, "_CATALOG", manifest)
    requests = []

    def get(url, timeout):
        requests.append(url)
        assert 0 < timeout <= 60
        return Reply(files[url])

    def opener(proxy, redirect):
        assert proxy.proxies == {}
        return SimpleNamespace(open=get)

    monkeypatch.setattr(data, "build_opener", opener)
    return files, requests


def test_only_catalog_ids_resolve_to_downloads(server, tmp_path):
    _, requests = server
    for kind, key in [("datasets", "../../iris"), ("https://example.org", "iris"), ("models", []),
                      ([], "iris"), ("datasets", "gpt2"), ("models", "https://example.org")]:
        with pytest.raises(ValueError):
            data.acquire(kind, key, tmp_path, print)
    assert not requests
    original = data.catalog()["datasets"]["iris"]["files"]
    changed = data.catalog()
    changed["datasets"]["iris"]["files"][0].update(name="../remote", url="https://example.org")
    result = data.acquire("datasets", "iris", tmp_path, print)
    assert requests == [original[0]["url"]]
    assert result == original
    result[0].clear()
    assert data.catalog()["datasets"]["iris"]["files"] == original


def test_cache_resume_and_detect_same_size_changes(server, tmp_path):
    files, requests = server
    manifest = data.catalog()["models"]["gpt2"]["files"]
    paths = [tmp_path / item["name"] for item in manifest]
    urls = [item["url"] for item in manifest]
    before = files[urls[1]]
    files[urls[1]] = b"?" * len(before)
    with pytest.raises(ValueError, match="hash"):
        data.acquire("models", "gpt2", tmp_path, print)
    assert list(tmp_path.iterdir()) == [paths[0]] and requests == urls[:2]
    files[urls[1]] = before
    messages = []
    assert data.acquire("models", "gpt2", tmp_path, messages.append) == manifest
    assert requests == urls[:2] + urls[1:]
    assert all(any(item["name"] in m for m in messages) for item in manifest)
    tampered = b"?" * len(files[urls[2]])
    paths[2].write_bytes(tampered)
    with pytest.raises(ValueError, match="hash"):
        data.acquire("models", "gpt2", tmp_path, print)
    assert requests == urls[:2] + urls[1:] and paths[2].read_bytes() == tampered


@pytest.mark.parametrize("fault", ["too_long", "short", "status", "timed_out", "deadline"])
def test_invalid_downloads_leave_no_partial_file(server, tmp_path, monkeypatch, fault):
    files, requests = server
    url = data.catalog()["datasets"]["iris"]["files"][0]["url"]
    if fault == "too_long":
        files[url] += b"\x00"
    elif fault == "short":
        files[url] = files[url][:-1]
    elif fault == "status":
        monkeypatch.setattr(Reply, "status", 206)
    elif fault == "deadline":
        clock = iter([0, 3600])
        monkeypatch.setattr(data, "monotonic", lambda: next(clock))
    else:
        def fail(self, limit):
            raise TimeoutError("signed query")
        monkeypatch.setattr(Reply, "read1", fail)
    with pytest.raises(ValueError) as error:
        data.acquire("datasets", "iris", tmp_path, print)
    assert "signed query" not in str(error.value)
    assert requests == [url] and not list(tmp_path.iterdir())


def test_concurrent_write_is_verified_and_never_overwritten(server, tmp_path):
    target = tmp_path / "iris.csv"

    def concurrent_writer(message):
        if not target.exists():
            target.write_bytes(b"existing")

    with pytest.raises(ValueError, match="size"):
        data.acquire("datasets", "iris", tmp_path, concurrent_writer)
    assert target.read_bytes() == b"existing" and list(tmp_path.iterdir()) == [target]


def test_reject_non_file(server, tmp_path):
    (tmp_path / "iris.csv").mkdir()
    with pytest.raises(ValueError, match="regular"):
        data.acquire("datasets", "iris", tmp_path, print)
    assert not server[1]


def test_reject_cache_aliases(server, tmp_path):
    files, requests = server
    iris = data.catalog()["datasets"]["iris"]["files"][0]
    actual = tmp_path / "actual"
    actual.write_bytes(files[iris["url"]])
    try:
        (tmp_path / "iris.csv").symlink_to(actual)
    except OSError:
        pytest.skip("Creating symlinks unavailable")
    with pytest.raises(ValueError, match="regular"):
        data.acquire("datasets", "iris", tmp_path, print)
    with pytest.raises(ValueError, match="regular"):
        data.partition("iris", tmp_path, 2, 0)
    assert not requests


@pytest.mark.parametrize("target", [
    "http://huggingface.co/model", "https://huggingface.co:444/file", "https://huggingface.co@example.org/",
    "https://user@huggingface.co/file", "https://127.0.0.1/", "https://example.cdn.hf.co.example.org/",
])
def test_reject_redirects_outside_hub(target):
    with pytest.raises(ValueError):
        data._Redirect().redirect_request(Request("https://huggingface.co/"), None, 302, "", {}, target)


def test_only_hub_requests_may_use_hub_cdn_redirects():
    redirect = data._Redirect()
    cdn = "https://cas-bridge.xethub.hf.co/model"
    assert redirect.redirect_request(Request("https://huggingface.co/"), None, 302, "", {}, cdn).full_url == cdn
    with pytest.raises(ValueError):
        redirect.redirect_request(Request("https://archive.ics.uci.edu/"), None, 302, "", {}, cdn)


def test_paired_units_do_not_overflow_or_overlap(server, tmp_path):
    data.acquire("datasets", "shakespeare", tmp_path, print)
    split = data.partition("shakespeare", tmp_path, 2, 42)
    assert len(split["dev"]) == len(split["final"]) == 2
    units = set(split["dev"] + split["final"])
    assert len(units) == 4 and units <= {c * 768 for c in "abcde"}
    assert split == json.loads(json.dumps(data.partition("shakespeare", tmp_path, 2, 42)))
    (tmp_path / "shakespeare.txt").write_bytes(b"x" * (5 * 768 + 4))
    with pytest.raises(ValueError, match="hash"):
        data.partition("shakespeare", tmp_path, 2, 42)


def test_no_duplicate_iris_rows_across_splits(server, tmp_path):
    data.acquire("datasets", "iris", tmp_path, print)
    split = data.partition("iris", tmp_path, 2, 0)
    assert set(split["dev"] + split["final"]) == {"1,A", "2,B", "3,C", "4,D"}
    with pytest.raises(ValueError, match="distinct"):
        data.partition("iris", tmp_path, 3, 0)
    for count, seed in ((0, 0), (True, 0), (1, "0"), (65, 0), (1, False)):
        with pytest.raises(ValueError, match="sample"):
            data.partition("iris", tmp_path, count, seed)
