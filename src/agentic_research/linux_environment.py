"""Trusted Linux provisioning helper. No model-authored commands or paths are accepted."""

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


BASE = Path(__file__).resolve().parent
PACKAGES = ("numpy", "scipy", "pandas", "scikit-learn", "torch", "transformers", "safetensors")
LIMITS = dict(cpus=2, pids=128, memory_mb=6144, tmpfs_mb=128, timeout_seconds=120,
              source_bytes=65536, input_bytes=524288, stdout_bytes=65536, stderr_bytes=16384)
# Ubuntu Jammy amd64, verified against the distribution's signed package index.
_BWRAP = dict(url="https://archive.ubuntu.com/ubuntu/pool/main/b/bubblewrap/"
              "bubblewrap_0.6.1-1ubuntu0.3_amd64.deb", bytes=46314,
              sha256="706763714e5d19fc7ab2572a6418506e3a4a5d5960e99309707b58117e6b40cb")
_EXECUTABLE = "bf6cf3d4456665f5d80c14eb79a76e0ce87b39a0883e614a161658b4ec33492c"


def wheels(packages):
    """Resolve only dependencies of selected catalog entries, from the packaged lock."""
    if not isinstance(packages, list) or any(name not in PACKAGES for name in packages):
        raise ValueError("Select packages from the catalog")
    lock = json.loads((BASE / "linux_wheels.json").read_text("utf-8"))
    pending, found = list(packages), {}
    while pending:
        name = pending.pop()
        if name not in found:
            found[name] = lock[name]
            pending.extend(lock[name]["requires"])
    return dict(sorted(found.items()))


def _file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular file")
    h = sha256()
    with path.open("rb") as handle:
        while block := handle.read(2**20):
            h.update(block)
    return h.hexdigest()


def _verified(path, item):
    if path.stat().st_size != item["bytes"] or _file(path) != item["sha256"]:
        raise ValueError("Resource failed integrity check")


def _tree(path):
    h = sha256()
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Invalid package directory")
    for file in sorted(path.rglob("*")):
        if file.is_symlink():
            raise ValueError("Unexpected symbolic link")
        if file.is_file():
            h.update(file.relative_to(path).as_posix().encode() + b"\0" + _file(file).encode())
    return h.hexdigest()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected package redirect")


def _fetch(folder, item):
    url = item["url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"files.pythonhosted.org", "archive.ubuntu.com"}:
        raise ValueError("Unknown package source")
    dest = folder / Path(parsed.path).name
    if not dest.exists():
        with TemporaryDirectory(dir=folder) as staging:
            path = Path(staging) / dest.name
            with build_opener(ProxyHandler({}), _NoRedirect()).open(url, timeout=90) as response, path.open("xb") as output:
                if response.geturl() != url:
                    raise ValueError("Unexpected package redirect")
                while block := response.read(2**20):
                    if output.tell() + len(block) > item["bytes"]:
                        raise ValueError("Unexpected package size")
                    output.write(block)
            _verified(path, item)
            try:
                dest.hardlink_to(path)
            except FileExistsError:
                pass
    _verified(dest, item)
    return dest


def _tool(root, install):
    path = root / "bubblewrap/usr/bin/bwrap"
    if install and not path.exists():
        deb = _fetch(root, _BWRAP)
        with TemporaryDirectory(dir=root) as tmp:
            subprocess.run(["/usr/bin/dpkg-deb", "-x", str(deb), tmp], timeout=30, check=True,
                           stdout=subprocess.DEVNULL)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.hardlink_to(Path(tmp) / "usr/bin/bwrap")
    if _file(path) != _EXECUTABLE or path.stat().st_mode & 0o6000:
        raise ValueError("Unexpected isolation tool")
    return path


def _install(root, lock, extra=None):
    """Keep installation and resolution separate. pip receives verified local wheels only."""
    cache = root / "wheels"
    cache.mkdir(exist_ok=True, mode=0o700)
    if cache.is_symlink():
        raise ValueError("Invalid wheel cache")
    paths = [_fetch(cache, item) for item in lock.values()]
    reviewed = {}
    for name, item in (extra or {}).items():
        if (name in lock or not re.fullmatch(
                r"https://files\.pythonhosted\.org/packages/[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{60}/[\w.-]+\.whl",
                item["url"], re.ASCII) or not re.fullmatch("[0-9a-f]{64}", item["metadata_sha256"])):
            raise ValueError("Unexpected wheel source")
        reviewed[name] = (item, _fetch(cache, item))
    with TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "packages"
        path.mkdir()
        if paths:
            subprocess.run(["/usr/bin/python3", "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
                            "install", "--only-binary=:all:", "--no-deps", "--no-index", "--no-compile",
                            "--no-cache-dir", "--ignore-installed", "--target", str(path), *map(str, paths)],
                           env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "PIP_CONFIG_FILE": "/dev/null"},
                           stdout=subprocess.DEVNULL, timeout=1200, check=True)
        if reviewed:
            if __package__:
                from .wheel_install import install
            else:
                from wheel_install import install
            install(path, reviewed)
        digest = _tree(path)
        directory = root / digest
        if not directory.exists():
            path.rename(directory)
        elif _tree(directory) != digest:
            raise ValueError("Installed files changed")
        return digest


def _model(root, request, install):
    files = request.get("model_files")
    if not files:
        return None
    expected = {"config.json", "tokenizer.json", "model.safetensors"}
    if {f["name"] for f in files} != expected:
        raise ValueError("Unexpected model files")
    target = root / ("weights-" + sha256(json.dumps(files, sort_keys=True).encode()).hexdigest())
    if install and not target.exists():
        with TemporaryDirectory(dir=root) as temp:
            path = Path(temp) / "model"
            path.mkdir()
            for f in files:
                source = Path(request["model_dir"]) / f["name"]
                if source.is_symlink() or not source.is_file():
                    raise ValueError("Invalid model file")
                shipped = path / f["name"]
                shutil.copyfile(source, shipped)
                _verified(shipped, f)
            path.rename(target)
    if target.is_symlink() or {p.name for p in target.iterdir()} != expected:
        raise ValueError("Model directory changed")
    for f in files:
        _verified(target / f["name"], f)
    return target


def _directory(root, digest):
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid environment ID")
    path = root / digest
    if _tree(path) != digest:
        raise ValueError("Installed files changed")
    return path


def main(request):
    if (sys.version_info[:2] != (3, 10) or platform.machine() != "x86_64" or os.getuid() == 0
            or not Path("/usr/bin/systemd-run").is_file()):
        raise ValueError("Requires non-root CPython 3.10 on Linux amd64")
    os.umask(0o077)
    root = Path.home() / ".cache/agentic-research/lab-v1"
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o022:
        raise ValueError("Unsafe local environment cache")
    operation = request["operation"]
    sys.path.insert(0, str(BASE))
    if (request.get("hub") or "extra" in request) and sys.version_info[:3] != (3, 10, 12):
        raise ValueError("Reviewed wheels require the registered interpreter")
    install = operation == "install"
    tool = _tool(root, install)
    lock = wheels(request["packages"])
    if install and "extra" in request:
        # A newly resolved wheel can require a bundled transitive dependency
        # without requiring its parent. Never accept a replacement bundled URL.
        bundled = wheels(list(PACKAGES))
        lock = {name: bundled[name] for name in request["bundled"]}
        extra = request["extra"]
        payload = json.dumps({**lock, **extra}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if set(extra).intersection(bundled) or sha256(payload.encode()).hexdigest() != request["lock"]:
            raise ValueError("Worker dependency lock differs from approval")
    model = _model(root, request, install)
    if install:
        return dict(installed=_install(root, lock, request.get("extra")))
    packages = _directory(root, request["installed"])
    if operation != "run" or request["device"] not in {"cpu", "cuda"}:
        raise ValueError("Unknown sandbox request")
    from linux_sandbox import run
    return run(tool, packages, model, request["device"], request["source"], request["inputs"], LIMITS.copy())


if __name__ == "__main__":
    try:
        print(json.dumps(main(json.load(sys.stdin)), allow_nan=False))
    except Exception as exc:
        # Never echo private host paths, program text or package-manager diagnostics.
        print(json.dumps({"failed": type(exc).__name__}))
