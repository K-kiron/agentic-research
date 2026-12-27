"""Anonymous metadata discovery and content-addressed acquisition, using only local fixtures."""

from copy import deepcopy
import hashlib
from io import BytesIO
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from agentic_research import hub_resources as hub


REV = "a1" * 20
MODEL = "new-lab/unlisted-model"
DATA = "another-team/research"
FILE = "splits/valid.txt"


def _sibling(name, raw, lfs=False):
    size = len(raw)
    blob = hashlib.sha1(f"blob {size}\0".encode() + raw, usedforsecurity=False)
    row = dict(rfilename=name, size=size, blobId=blob.hexdigest())
    if lfs:
        row["lfs"] = dict(size=size, sha256=hashlib.sha256(raw).hexdigest())
    return row


def _info(repo, files):
    return dict(id=repo, sha=REV, private=False, disabled=False, gated=False,
                cardData={"license": "apache-2.0"}, tags=["license:apache-2.0"],
                config={"architectures": ["GPTNeoXForCausalLM"]}, siblings=[
                    _sibling(k, v, k.endswith((".txt", ".safetensors"))) for k, v in files.items()])


class Reply(BytesIO):
    status = 200


@pytest.fixture
def server(monkeypatch):
    model = {"config.json": b'{"model_type":"gpt_neox"}', "tokenizer.json": b'{}',
             "model.safetensors": b"weights", "pytorch_model.bin": b"ignore", "code.py": b"ignore"}
    dataset = {FILE: ("".join(c * 768 for c in "abcdea") + "tail").encode(),
               "train.csv": b"id,text\n1,a\n2,b\n3,\"c,d\"\n4,e\n1,a\n",
               "tiny.jsonl": b'{"x":1}\n {"x":1}\n\n{"x":2}\n{"x":3}\n{"x":4}\n',
               "README.md": b"ignore", "not-data.py": b"ignore", "../secret.txt": b"ignore"}
    metadata = {"models": _info(MODEL, model), "datasets": _info(DATA, dataset)}
    queries, downloads = [], []
    files = {**model, **dataset}

    def get_meta(url, timeout):
        assert 0 < timeout <= 15
        parts = urlsplit(url)
        assert (parts.scheme, parts.netloc) == ("https", "huggingface.co")
        kind = parts.path.split("/")[2]
        info = metadata[kind]
        queries.append(parts)
        if parts.path == f"/api/{kind}":
            item = {k: info[k] for k in ("id", "sha", "private", "disabled", "gated")}
            payload = [dict(item, id="invalid", gated="auto"), dict(item, id="../bad"), item, item]
        else:
            repo = MODEL if kind == "models" else DATA
            assert parts.path == f"/api/{kind}/{repo}/revision/{REV}" and parts.query == "blobs=true"
            payload = info
        return Reply(json.dumps(payload).encode())

    def get_bytes(url, timeout):
        assert 0 < timeout <= 60
        downloads.append(url)
        name = url.split(f"/resolve/{REV}/")[1]
        return Reply(files[name])

    def opener(proxy, redirect):
        assert proxy.proxies == {}
        return SimpleNamespace(open=get_meta if isinstance(redirect, hub._NoRedirect) else get_bytes)

    monkeypatch.setattr(hub, "build_opener", opener)
    monkeypatch.setattr(hub.data, "build_opener", opener)
    return SimpleNamespace(metadata=metadata, queries=queries, files=files, downloads=downloads)


def test_search_is_metadata_only_and_bounded(server):
    model, = hub.search("models", "test+ 70m")
    assert parse_qs(server.queries[0].query)["search"] == ["test+ 70m"]
    assert model["id"] == MODEL and model["architecture"] == "GPTNeoXForCausalLM"
    assert {f["name"] for f in model["files"]} == {"config.json", "tokenizer.json", "model.safetensors"}
    dataset, = hub.search("datasets", DATA)
    assert dataset["id"] == DATA
    assert {f["name"] for f in dataset["files"]} == {FILE, "train.csv", "tiny.jsonl"}
    assert dataset["license"] == "apache-2.0" and dataset["revision"] == REV
    assert dataset["license_source"] == f"https://huggingface.co/datasets/{DATA}/blob/{REV}/README.md"
    assert len(server.queries) == 4 and not server.downloads


@pytest.mark.parametrize("query,limit", [("x&token=1", 1), ("", 1), (42, 1), ("abc", True),
                                         ("x" * 129, 1), ("abc", 11), ("https://example.org", 5)])
def test_search_rejects_invalid_requests_before_connecting(server, query, limit):
    with pytest.raises(ValueError):
        hub.search("models", query, limit)
    assert not server.queries and not server.downloads


@pytest.mark.parametrize("changes", [
    dict(gated="manual"), dict(private=True), dict(disabled=None), dict(private=0),
    dict(sha="c" * 40), dict(id="somebody/else"), dict(cardData={}),
    dict(cardData={"license": ["mit", "apache-2.0"]}), dict(cardData={"license": "mit"}),
    dict(tags=["license:apache-2.0", "license:mit"]), dict(tags=[]),
    dict(cardData={"license": "other"}, tags=["license:other"]),
    dict(cardData={"license": "apache-2.0", "license_link": "https://example.org"}),
    dict(config={"auto_map": {}, "architectures": ["Model"]}), dict(config={}), dict(siblings=[]),
])
def test_public_status_identity_license_and_architecture_are_rechecked(server, changes):
    server.metadata["models"].update(changes)
    with pytest.raises(ValueError):
        hub.resolve("models", MODEL, REV)
    assert not server.downloads


@pytest.mark.parametrize("ref", [
    ("datasets", "../invalid", REV, FILE), ("models", MODEL, "main"), ("spaces", MODEL, REV),
    ("models", "a/b/c", REV), ("models", MODEL, REV, "custom.py"), ("models", "https://x", REV),
    *[("datasets", DATA, REV, path) for path in ("../a.txt", r"a\b.csv", "x/%2F.txt", "NUL.csv", "C:x.txt",
                                               "/a.csv", "a//b.txt", "foo.txt?x=1", "a.txt/../b.txt", "a.py")],
])
def test_do_not_accept_model_supplied_urls_paths_or_unpinned_refs(server, ref):
    with pytest.raises(ValueError):
        hub.resolve(*ref)
    assert not server.queries and not server.downloads


@pytest.mark.parametrize("change", ["duplicate", "oversize", "wrong_lfs_size", "git_only", "missing_git_id"])
def test_require_complete_bounded_file_identities(server, change):
    rows = server.metadata["models"]["siblings"]
    if change == "duplicate":
        rows.append(rows[0])
    elif change == "oversize":
        rows[2]["size"] = rows[2]["lfs"]["size"] = 2**31 + 1
    elif change == "wrong_lfs_size":
        rows[2]["lfs"]["size"] -= 1
    elif change == "git_only":
        del rows[2]["lfs"]
    else:
        del rows[0]["blobId"]
    with pytest.raises(ValueError):
        hub.resolve("models", MODEL, REV)
    assert not server.downloads


def test_approved_model_files_only_and_cache_revalidation(server, tmp_path):
    lock = hub.resolve("models", MODEL, REV)
    assert hub.validate(json.loads(json.dumps(lock))) == lock
    assert "git_sha1" in lock["files"][0] and "sha256" in lock["files"][2]
    assert not server.downloads
    hub.acquire(lock, tmp_path, print)
    assert server.downloads == [f["url"] for f in lock["files"]]
    assert len(list(tmp_path.iterdir())) == 3
    manifest = hub.verified_files(lock, tmp_path)
    for f in manifest:
        assert f["sha256"] == hashlib.sha256(server.files[f["name"]]).hexdigest()
    hub.acquire(lock, tmp_path, print)
    assert len(server.downloads) == 3
    (tmp_path / "tokenizer.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="digest"):
        hub.acquire(lock, tmp_path, print)
    with pytest.raises(ValueError, match="digest"):
        hub.verified_files(lock, tmp_path)
    assert len(server.downloads) == 3


@pytest.mark.parametrize("field,value", [
    ("name", "../x.txt"), ("url", "https://example.org"), ("bytes", True),
    ("sha256", "bad"), ("git_sha1", "0" * 40),
])
def test_offline_manifest_tampering_never_controls_downloads(server, tmp_path, field, value):
    lock = hub.resolve("datasets", DATA, REV, FILE)
    lock["files"][0][field] = value
    with pytest.raises(ValueError):
        hub.acquire(lock, tmp_path, print)
    assert len(server.queries) == 1 and not server.downloads


def test_license_or_hash_drift_after_approval_blocks_every_download(server, tmp_path):
    lock = hub.resolve("datasets", DATA, REV, FILE)
    info = server.metadata["datasets"]
    before = deepcopy(info)
    info.update(cardData={"license": "mit"}, tags=["license:mit"])
    with pytest.raises(ValueError, match="after approval"):
        hub.acquire(lock, tmp_path, print)
    info.update(before)
    info["siblings"][0]["lfs"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="after approval"):
        hub.acquire(lock, tmp_path, print)
    assert not server.downloads


def test_fail_closed_on_unverified_download_or_modified_split_input(server, tmp_path):
    lock = hub.resolve("datasets", DATA, REV, FILE)
    original = server.files[FILE]
    server.files[FILE] = b"a" * len(original)
    with pytest.raises(ValueError, match="digest"):
        hub.acquire(lock, tmp_path, print)
    assert not list(tmp_path.iterdir())
    server.files[FILE] = original
    hub.acquire(lock, tmp_path, print)
    (tmp_path / "valid.txt").write_bytes(b"edited")
    with pytest.raises(ValueError, match="size"):
        hub.partition(lock, tmp_path, 2, 11)


@pytest.mark.parametrize("name", [FILE, "train.csv", "tiny.jsonl"])
def test_paired_units_are_distinct_bounded_and_reproducible(server, tmp_path, name):
    lock = hub.resolve("datasets", DATA, REV, name)
    hub.acquire(lock, tmp_path, print)
    assert server.downloads == [f"https://huggingface.co/datasets/{DATA}/resolve/{REV}/{name}"]
    split = hub.partition(lock, tmp_path, 2, 42)
    assert split == hub.partition(lock, tmp_path, 2, 42)
    rows = set(split["dev"] + split["final"])
    assert len(rows) == 4
    if name == FILE:
        assert rows <= {c * 768 for c in "abcde"}
    elif name.endswith("csv"):
        assert {json.loads(s)["text"] for s in rows} == {"a", "b", "c,d", "e"}
    else:
        assert {json.loads(s)["x"] for s in rows} == {1, 2, 3, 4}
    with pytest.raises(ValueError, match="distinct"):
        hub.partition(lock, tmp_path, 3, 42)


@pytest.mark.parametrize("name,content", [
    ("bad.csv", b"x,x\n1,a\n2,b"), ("bad.csv", b"x,y\n1\n2"), ("bad.jsonl", b'{\n{"a":3}'),
    ("bad.jsonl", b'{"a":1,"a":2}'), ("bad.jsonl", b"[]"), ("bad.txt", b"\0" * 2000),
    ("bad.csv", b"id,text\n1,ok\n2,\0"), ("bad.jsonl", b'{"a":"' + b"z" * 16_384 + b'"}'),
    ("bad.jsonl", b'{"a":"\\ud800"}'),
])
def test_reject_unusable_records(server, tmp_path, name, content):
    server.files[name] = content
    server.metadata["datasets"]["siblings"].append(_sibling(name, content))
    lock = hub.resolve("datasets", DATA, REV, name)
    hub.acquire(lock, tmp_path, print)
    with pytest.raises(ValueError):
        hub.partition(lock, tmp_path, 1, 1)


def test_restrict_metadata_redirects_size_and_untrusted_error_text(server, monkeypatch):
    with pytest.raises(ValueError):
        hub._NoRedirect().redirect_request(None)
    monkeypatch.setattr(hub, "_META_BYTES", 16)
    with pytest.raises(ValueError, match="verify Hub metadata"):
        hub.search("datasets", DATA)
    assert not server.downloads
