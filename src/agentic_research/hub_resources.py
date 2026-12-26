"""Public Hub search, immutable file manifests and offline paired input preparation."""

import csv
import hashlib
from http.client import HTTPException
from io import StringIO
import json
from pathlib import Path
from random import Random
import re
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from . import experiment_data as data
from .contracts import strict_loads


_HUB = "https://huggingface.co"
_MODEL = {"config.json": 1024**2, "tokenizer.json": 32 * 1024**2, "model.safetensors": 2 * 1024**3}
_DATA_BYTES = 32 * 1024**2
_META_BYTES = 2 * 1024**2
_FORMATS = {
    "txt": "One non-overlapping 768-character block. The incomplete tail is omitted. Blocks may cross documents.",
    "csv": "One CSV row as a JSON object string. The first row supplies unique column names.",
    "jsonl": "One nonblank JSON line as a JSON object string.",
}
_LICENSES = {
    "mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "cc0-1.0",
    "cc-by-4.0", "cc-by-sa-4.0", "cdla-sharing-1.0", "cdla-permissive-1.0", "cdla-permissive-2.0",
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected Hub metadata redirect")


def _metadata(route):
    deadline = monotonic() + 20
    payload = bytearray()
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        with opener.open(_HUB + "/api/" + route, timeout=10) as response:
            if response.status != 200:
                raise ValueError()
            while chunk := response.read1(65536):
                if monotonic() > deadline or len(payload) + len(chunk) > _META_BYTES:
                    raise ValueError()
                payload.extend(chunk)
        return strict_loads(payload.decode("utf-8"))
    except (OSError, HTTPException, ValueError, RecursionError):
        raise ValueError("Could not verify Hub metadata") from None


def _identity(kind, repo, revision):
    if kind not in ("models", "datasets"):
        raise ValueError("Expected models or datasets")
    if (not isinstance(repo, str) or not re.fullmatch(r"[\w.-]{1,96}(/[\w.-]{1,96})?", repo, re.ASCII)
            or ".." in repo or "--" in repo or repo.endswith(".git")
            or any(part.strip(".-") != part for part in repo.split("/"))):
        raise ValueError("Invalid Hub identifier")
    if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Pin a full Hub commit")
    return _HUB + ("/datasets/" if kind == "datasets" else "/") + repo


def _format(name):
    if (not isinstance(name, str) or len(name) > 220 or ".." in name
            or any(not re.fullmatch(r"[\w-](?:[\w.-]{0,94}[\w-])?", part, re.ASCII) for part in name.split("/"))):
        raise ValueError("Invalid dataset path")
    leaf = name.split("/")[-1]
    if re.fullmatch("con|prn|aux|nul|com[0-9]|lpt[0-9]", leaf.split(".")[0], re.IGNORECASE):
        raise ValueError("Reserved dataset filename")
    ext = leaf.rpartition(".")[2].lower()
    if "." not in leaf or ext not in _FORMATS:
        raise ValueError("Unsupported dataset format")
    return ext


def _public(info):
    return isinstance(info, dict) and all(info.get(k) is False for k in ("private", "gated", "disabled"))


def _file(base, revision, name, size, digest):
    cap = _MODEL.get(name, _DATA_BYTES)
    if type(size) is not int or not 0 < size <= cap:
        raise ValueError("Resource exceeds supported size")
    lfs = digest.get("sha256")
    git = digest.get("git_sha1")
    valid_lfs = isinstance(lfs, str) and re.fullmatch("[0-9a-f]{64}", lfs)
    valid_git = isinstance(git, str) and re.fullmatch("[0-9a-f]{40}", git) and name != "model.safetensors"
    if len(digest) != 1 or not (valid_lfs or valid_git):
        raise ValueError("Missing or invalid file identity")
    return dict(name=name.split("/")[-1], bytes=size, url=f"{base}/resolve/{revision}/{name}", **digest)


def _entry(base, revision, row):
    size = row.get("size")
    if "lfs" in row:
        lfs = row["lfs"]
        if not isinstance(lfs, dict) or type(lfs.get("size")) is not int or lfs["size"] != size:
            raise ValueError("Inconsistent LFS metadata")
        digest = dict(sha256=lfs.get("sha256"))
    else:
        digest = dict(git_sha1=row.get("blobId"))
    return _file(base, revision, row["rfilename"], size, digest)


def _common(kind, repo, revision, license_id, architecture=None):
    base = _identity(kind, repo, revision)
    if not isinstance(license_id, str) or license_id not in _LICENSES:
        raise ValueError("Unsupported or unspecified Hub license")
    item = dict(kind=kind, repo=repo, revision=revision, title=repo, source=f"{base}/tree/{revision}",
                license=license_id, license_source=f"{base}/blob/{revision}/README.md",
                license_note="Hub card declaration. Review the license, upstream terms and redistribution "
                             "conditions before use. The declaration does not establish rights to all content.")
    if kind == "models":
        if not isinstance(architecture, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,95}", architecture):
            raise ValueError("Missing or invalid model architecture")
        item.update(architecture=architecture, description=f"{architecture}. Local config, fast tokenizer "
                    "and safetensors only. No repository code. Check compatibility before running.")
    else:
        item.update(max_samples=64, description="UTF-8. Distinct records are sampled without replacement "
                    "across two splits. Records may still be dependent.")
    return item


def _inspect(kind, repo, revision):
    base = _identity(kind, repo, revision)
    info = _metadata(f"{kind}/{repo}/revision/{revision}?blobs=true")
    if not _public(info) or info.get("id") != repo or info.get("sha") != revision:
        raise ValueError("Expected a public, ungated repository at the requested revision")
    card, tags = info.get("cardData"), info.get("tags")
    license_id = card.get("license") if isinstance(card, dict) else None
    if (not isinstance(license_id, str) or card.get("license_name") or card.get("license_link")
            or not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)
            or [tag for tag in tags if tag.startswith("license:")] != ["license:" + license_id]):
        raise ValueError("Missing or ambiguous Hub license")
    architecture = None
    if kind == "models":
        config = info.get("config")
        if not isinstance(config, dict) or "auto_map" in config:
            raise ValueError("Unsupported model configuration")
        names = config.get("architectures")
        if not isinstance(names, list) or len(names) != 1:
            raise ValueError("Expected one native architecture")
        architecture = names[0]
    common = _common(kind, repo, revision, license_id, architecture)
    siblings = info.get("siblings")
    if not isinstance(siblings, list):
        raise ValueError("Missing Hub file list")
    files, seen = {}, set()
    for row in siblings:
        name = row.get("rfilename") if isinstance(row, dict) else None
        if not isinstance(name, str) or name in seen:
            raise ValueError("Invalid or duplicate Hub filename")
        seen.add(name)
        if kind == "models":
            if name in _MODEL:
                files[name] = _entry(base, revision, row)
        else:
            try:
                _format(name)
                files[name] = _entry(base, revision, row)
            except ValueError:
                continue
    if not files or (kind == "models" and set(files) != set(_MODEL)):
        raise ValueError("No compatible Hub files")
    return common, files


def search(kind, query, limit=5):
    """Read only bounded metadata. Treat search results as hints until rechecking the pinned revision."""
    if (kind not in ("models", "datasets") or type(limit) is not int or not 1 <= limit <= 10
            or not isinstance(query, str) or not query.strip() or len(query) > 128
            or not re.fullmatch(r"[\w. /+-]+", query)):
        raise ValueError("Expected a short Hub search term")
    args = urlencode({"search": query.strip(), "sort": "downloads", "limit": 10,
                      "expand[]": ["sha", "private", "gated", "disabled"]}, doseq=True)
    rows = _metadata(f"{kind}?{args}")
    if not isinstance(rows, list):
        raise ValueError("Invalid Hub search response")
    results = []
    deadline = monotonic() + 45
    for row in rows[:10]:
        if monotonic() > deadline:
            break
        if not _public(row) or any(item["id"] == row.get("id") for item in results):
            continue
        try:
            common, files = _inspect(kind, row.get("id"), row.get("sha"))
        except ValueError:
            continue
        summary = [dict(name=name, bytes=info["bytes"]) for name, info in list(files.items())[:20]]
        results.append(dict(common, id=common["repo"], files=summary))
        if len(results) == limit:
            break
    return results


def resolve(kind, repo, revision, filename=None):
    """Generate a lock with a closed set of downloads and destination filenames."""
    if kind == "datasets":
        fmt = _format(filename)
    elif filename is not None:
        raise ValueError("Cannot select arbitrary model files")
    common, files = _inspect(kind, repo, revision)
    if kind == "datasets":
        if filename not in files:
            raise ValueError("Dataset file unavailable")
        return dict(common, filename=filename, unit=_FORMATS[fmt], files=[files[filename]])
    return dict(common, files=[files[name] for name in _MODEL])


def validate(item):
    """Check the lock offline before any use of its paths, addresses or advertised sizes."""
    if not isinstance(item, dict):
        raise ValueError("Invalid Hub lock")
    kind, repo, revision = (item.get(k) for k in ("kind", "repo", "revision"))
    base = _identity(kind, repo, revision)
    expected = _common(kind, repo, revision, item.get("license"), item.get("architecture"))
    names = list(_MODEL)
    if kind == "datasets":
        name = item.get("filename")
        expected.update(filename=name, unit=_FORMATS[_format(name)])
        names = [name]
    files = item.get("files")
    if not isinstance(files, list) or len(files) != len(names):
        raise ValueError("Incomplete Hub lock")
    expected["files"] = []
    for name, row in zip(names, files):
        if not isinstance(row, dict):
            raise ValueError("Invalid locked file")
        digest = {k: row[k] for k in ("sha256", "git_sha1") if k in row}
        expected["files"].append(_file(base, revision, name, row.get("bytes"), digest))
    if expected != item:
        raise ValueError("Inconsistent Hub lock")
    return expected


def _verify(path, file, *, read=False):
    size = file["bytes"]
    if data._local(path).st_size != size:
        raise ValueError("Hub file size changed")
    h = hashlib.sha256()
    git = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False) if "git_sha1" in file else None
    raw = bytearray() if read else None
    with path.open("rb") as stream:
        left = size
        while block := stream.read(min(1024**2, left + 1)):
            left -= len(block)
            if left < 0:
                raise ValueError("Hub file grew while checking")
            h.update(block)
            if git:
                git.update(block)
            if read:
                raw.extend(block)
    matched = git.hexdigest() == file["git_sha1"] if git else h.hexdigest() == file["sha256"]
    if left or not matched:
        raise ValueError("Hub file digest changed")
    return raw.decode("utf-8-sig") if read else h.hexdigest()


def verified_files(item, directory):
    """Produce SHA-256 manifests for the isolated worker, also validating Git blob IDs."""
    lock = validate(item)
    directory = Path(directory)
    data._local(directory, directory=True)
    result = []
    for file in lock["files"]:
        sha = _verify(directory / file["name"], file)
        result.append(dict(name=file["name"], url=file["url"], bytes=file["bytes"], sha256=sha))
    return result


def acquire(item, directory, emit):
    """Only re-resolved URLs can be downloaded after approval. Never overwrite a changed cache."""
    lock = validate(item)
    fresh = resolve(lock["kind"], lock["repo"], lock["revision"], lock.get("filename"))
    if fresh != lock:
        raise ValueError("Hub manifest changed after approval")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    data._local(directory, directory=True)
    for file in fresh["files"]:
        path = directory / file["name"]
        if not path.exists() and not path.is_symlink():
            emit(f"正在下载 {path.name} · {file['bytes']} 字节")
            with TemporaryDirectory(dir=directory) as staging:
                tmp = Path(staging) / file["name"]
                data._download(file, tmp, emit)
                _verify(tmp, file)
                try:
                    path.hardlink_to(tmp)
                except FileExistsError:
                    _verify(path, file)
        else:
            _verify(path, file)
        method = "SHA-256" if "sha256" in file else "Git blob SHA-1"
        emit(f"已核对 {path.name} · {method}")


def _lines(text):
    for line in StringIO(text, newline=""):
        if len(line) > 16_384 or "\0" in line:
            raise ValueError("Invalid or oversized data line")
        yield line


def _records(fmt, text):
    if fmt == "txt":
        for i in range(0, len(text) - data._BLOCK + 1, data._BLOCK):
            yield text[i:i + data._BLOCK]
        return
    lines = _lines(text)
    if fmt == "csv":
        reader = csv.reader(lines, strict=True)
        columns = next(reader, [])
        if not columns or len(columns) != len(set(columns)) or not all(k.strip() for k in columns):
            raise ValueError("Expected unique CSV column names")
        rows = (dict(zip(columns, row, strict=True)) for row in reader if row)
    else:
        rows = (strict_loads(line) for line in lines if line.strip())
    for row in rows:
        if not isinstance(row, dict) or not row:
            raise ValueError("Expected one nonempty object per row")
        yield json.dumps(row, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def partition(item, directory, n, seed):
    """Verify the exact input bytes again. No row filtering based on experimental outcomes."""
    lock = validate(item)
    if lock["kind"] != "datasets" or type(n) is not int or not 1 <= n <= lock["max_samples"] or type(seed) is not int:
        raise ValueError("Invalid dataset or split parameters")
    file, = lock["files"]
    directory = Path(directory)
    data._local(directory, directory=True)
    text = _verify(directory / file["name"], file, read=True)
    pool = {}
    try:
        for record in _records(_format(lock["filename"]), text):
            # Keep even the largest 64-record split below the 512 KiB worker input limit.
            if "\0" in record or len(json.dumps(record)) > 7600 or len(pool) >= 250_000:
                raise ValueError()
            record.encode("utf-8")
            pool[record] = None
    except (csv.Error, RecursionError, ValueError):
        raise ValueError("Invalid or oversized Hub data records") from None
    if len(pool) < 2 * n:
        raise ValueError("Insufficient distinct Hub records")
    selected = Random(seed).sample(list(pool), 2 * n)
    return dict(dev=selected[:n], final=selected[n:])
