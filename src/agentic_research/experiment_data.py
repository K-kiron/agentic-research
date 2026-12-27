"""Pinned, host-acquired inputs. Only the assigned records enter an experiment."""

from copy import deepcopy
import hashlib
from http.client import HTTPException
from pathlib import Path
from random import Random
import stat
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


_TEXT_REV = "6f9487a6fe5b420b7ca9afb0d7c078e37c1d1b4e"
_TEXT_FILE = f"https://raw.githubusercontent.com/karpathy/char-rnn/{_TEXT_REV}/data/tinyshakespeare/input.txt"
_IRIS_FILE = "https://archive.ics.uci.edu/ml/machine-learning-databases/iris/bezdekIris.data"
_IRIS_HASH = "0fed2a99db77ec533a62dc66894d3ec6df3b58b6a8f3cf4a6b47e4086b7f97dc"
_GPT_REV = "607a30d783dfa663caf39e06633721c8d4cfcd7e"
_GPT = "https://huggingface.co/openai-community/gpt2"
_BLOCK = 768


def _weight(name, size, digest):
    return dict(name=name, url=f"{_GPT}/resolve/{_GPT_REV}/{name}", bytes=size, sha256=digest)


_CATALOG = {
    "datasets": {
        "shakespeare": dict(
            title="Tiny Shakespeare", license="MIT (char-rnn repository)",
            source=f"https://github.com/karpathy/char-rnn/tree/{_TEXT_REV}/data/tinyshakespeare",
            revision=_TEXT_REV, max_samples=64,
            unit=f"One contiguous {_BLOCK}-character English text block",
            description="Shakespeare excerpts from Andrej Karpathy's char-rnn corpus. Non-overlapping "
                        "blocks from the start, omitting the incomplete tail. Blocks can cross scene "
                        "boundaries and share a play. No claim of independence or absence from pretraining.",
            files=[dict(name="shakespeare.txt", url=_TEXT_FILE, bytes=1115394,
                        sha256="86c4e6aa9db7c042ec79f339dcb96d42b0075e16b8fc2e86bf0ca57e2dc565ed")],
        ),
        "iris": dict(
            title="Iris", license="CC BY 4.0", source="https://archive.ics.uci.edu/dataset/53/iris",
            revision="sha256:" + _IRIS_HASH, max_samples=64,
            unit="One unique headerless CSV row",
            description="Fisher (1936), UCI, doi:10.24432/C56C76, bezdekIris.data. Sepal length, sepal "
                        "width, petal length, petal width (cm), Iris-* species label. Blank lines and "
                        "exact duplicate rows removed. Random splits are not stratified.",
            files=[dict(name="iris.csv", url=_IRIS_FILE, bytes=4551, sha256=_IRIS_HASH)],
        ),
    },
    "models": {
        "gpt2": dict(
            title="GPT-2 Small", license="MIT", source=f"{_GPT}/tree/{_GPT_REV}", revision=_GPT_REV,
            description="English autoregressive language model. Local config, fast tokenizer and "
                        "safetensors weights. No remote code, pickle files or supplementary training data.",
            files=[
                _weight("config.json", 665, "0daed7749b4f02b8f76240d5444551d7b08712dab4d0adb8239c56ba823bb7b4"),
                _weight("tokenizer.json", 1355256,
                        "8414cab924d8b9b33013f0d221c5862f365ee9be39c5c2bfae8a5a9e970478a6"),
                _weight("model.safetensors", 548105171,
                        "248dfc3911869ec493c76e65bf2fcf7f615828b0254c12b473182f0f81d3a707"),
            ],
        ),
    },
}


def catalog():
    """Return displayable metadata without granting the caller mutable download authority."""
    return deepcopy(_CATALOG)


def _entry(kind, name):
    if not isinstance(kind, str) or not isinstance(name, str) or name not in _CATALOG.get(kind, {}):
        raise ValueError("Unknown experiment resource")
    return _CATALOG[kind][name]


class _Redirect(HTTPRedirectHandler):
    """Only model downloads require redirects, to the Hub's own HTTPS endpoints."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        host = target.hostname or ""
        if (urlsplit(req.full_url).hostname != "huggingface.co" or target.scheme != "https"
                or target.username is not None or target.port not in (None, 443)
                or not (host in {"huggingface.co", "cas-bridge.xethub.hf.co"} or host.endswith(".cdn.hf.co"))):
            raise ValueError("Unapproved experiment download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _local(path, *, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Use regular files in a local experiment cache")
    return info


def _verify(path, item, *, read_text=False):
    size = item["bytes"]
    if _local(path).st_size != size:
        raise ValueError(f"Experiment file size mismatch: {item['name']}")
    with path.open("rb") as stream:
        if read_text:
            data = stream.read(size + 1)
            digest = hashlib.sha256(data)
        else:
            digest = hashlib.file_digest(stream, "sha256")
    if digest.hexdigest() != item["sha256"]:
        raise ValueError(f"Experiment file hash mismatch: {item['name']}")
    if read_text:
        return data.decode("utf-8")


def _download(item, path, emit):
    # A model can select a catalog identifier but never a URL, proxy, command or path.
    opener = build_opener(ProxyHandler({}), _Redirect())
    size = item["bytes"]
    deadline = monotonic() + 1800
    interval = 64 * 1024**2
    milestone = interval
    try:
        with opener.open(item["url"], timeout=60) as response, path.open("xb") as output:
            if response.status != 200:
                raise ValueError()
            while True:
                chunk = response.read1(min(1024**2, size + 1 - output.tell()))
                if monotonic() > deadline or output.tell() + len(chunk) > size:
                    raise ValueError()
                if not chunk:
                    break
                output.write(chunk)
                if output.tell() >= milestone:
                    emit(f"{item['name']} · 已下载 {output.tell() * 100 // size}%")
                    milestone += interval
    except (HTTPException, OSError, ValueError):
        # In particular, never persist a signed CDN redirect or a server-supplied error body.
        raise ValueError(f"Download failed or exceeded limits: {item['name']}") from None


def acquire(kind, name, directory, emit):
    """Fetch missing files, resuming from verified files only. Never overwrite a bad cache."""
    files = _entry(kind, name)["files"]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    _local(directory, directory=True)
    for item in files:
        path = directory / item["name"]
        if not path.exists() and not path.is_symlink():
            emit(f"正在下载 {path.name} · {item['bytes']} 字节")
            with TemporaryDirectory(dir=directory) as staging:
                temporary = Path(staging) / path.name
                _download(item, temporary, emit)
                _verify(temporary, item)
                # Another project may have filled the cache during a long transfer.
                # Publish atomically without replacing its file.
                try:
                    path.hardlink_to(temporary)
                except FileExistsError:
                    _verify(path, item)
        else:
            _verify(path, item)
        emit(f"已核对 {path.name} · SHA-256")
    return deepcopy(files)


def partition(dataset, directory, n, seed):
    """Sample disjoint, unique records locally. Persist the split before any dispatch."""
    entry = _entry("datasets", dataset)
    if type(n) is not int or not 1 <= n <= entry["max_samples"] or type(seed) is not int:
        raise ValueError("Invalid experiment sample count or split seed")
    directory = Path(directory)
    _local(directory, directory=True)
    item, = entry["files"]
    text = _verify(directory / item["name"], item, read_text=True)
    if dataset == "shakespeare":
        units = [text[i:i + _BLOCK] for i in range(0, len(text) - _BLOCK + 1, _BLOCK)]
    elif dataset == "iris":
        units = [line for line in text.splitlines() if line.strip()]
    else:
        raise ValueError("Unknown dataset sampling unit")
    pool = list(dict.fromkeys(units))
    if len(pool) < 2 * n:
        raise ValueError("Insufficient distinct records for two splits")
    selected = Random(seed).sample(pool, 2 * n)
    return dict(dev=selected[:n], final=selected[n:])
