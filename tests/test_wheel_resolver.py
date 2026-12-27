"""Offline PyPI Simple index and wheel-specific metadata fixtures."""

from copy import deepcopy
from hashlib import sha256
import json
from time import monotonic

import pytest

from agentic_research import linux_environment as linux
from agentic_research import wheel_resolver as resolver

BASE = "https://files.pythonhosted.org/packages/aa/01/" + "b" * 60 + "/"


@pytest.fixture
def index(monkeypatch):
    projects, metadata, reads = {}, {}, []

    def register(name="layers", version="1.2", tag="py3-none-any", license_line="License-Expression: MIT",
                 python=">=3.9", requires=(), extra=""):
        file = f"{name.replace('-', '_')}-{version}-{tag}.whl"
        url = BASE + file
        lines = ["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}", f"Requires-Python: {python}",
                 *(f"Requires-Dist: {r}" for r in requires), license_line, extra, ""]
        raw = metadata[url + ".metadata"] = "\n".join(lines).encode()
        wheel = {"url": url, "filename": file, "size": 607, "hashes": {"sha256": "f" * 64},
                 "core-metadata": {"sha256": sha256(raw).hexdigest()}, "requires-python": python,
                 "yanked": False}
        projects.setdefault(f"https://pypi.org/simple/{name}/", dict(name=name, files=[]))["files"].append(wheel)
        return wheel

    def read(url, deadline):
        assert monotonic() < deadline
        reads.append(url)
        if url in projects:
            return json.dumps(projects[url]).encode()
        assert url.startswith(BASE) and url.endswith(".whl.metadata")
        return metadata[url]

    monkeypatch.setattr(resolver, "_read", read)
    return register, reads


def test_bundled_graph_pins_and_shared_children(index):
    register, reads = index
    register("einops", requires=["numpy>=2", "tqdm"])
    requested = ["torch", "transformers", "einops", "tqdm"]
    lock = resolver.resolve(requested)
    original = linux.wheels(["torch", "transformers"])
    assert {k: v for k, v in lock.items() if k != "einops"} == original
    assert lock["einops"]["license"] == "MIT"
    assert lock["einops"]["source"] == "https://pypi.org/project/einops/1.2/"
    assert lock["einops"]["requires"] == ["numpy", "tqdm"]
    assert lock["einops"]["constraints"] == {"numpy": ">=2", "tqdm": ""}
    assert len(reads) == 2
    resolver.validate(requested, json.loads(json.dumps(lock)))
    assert len(reads) == 2


def test_select_worker_wheel_and_markers(index):
    register, reads = index
    for tag in ("cp310-cp310-macosx_12_0_x86_64", "cp310-cp310-win_amd64", "cp313-cp313-manylinux_2_17_x86_64",
                "cp310-cp310-manylinux_2_36_x86_64", "cp310-cp310-manylinux_2_17_aarch64"):
        register(version="2.0", tag=tag)
    register(version="2.0rc1")
    register(version="3.0", python=">=3.11")
    register(version="4.0")["yanked"] = "invalid"
    register(version="5.0")["core-metadata"] = True
    register(version="1.1")
    selected = register(tag="cp38-abi3-manylinux2014_x86_64", requires=[
        'sample_lib>=1; sys_platform == "linux" and python_version < "3.11"',
        'sample-lib<3; platform_machine == "x86_64"',
        'nonexistent; sys_platform == "win32"', 'other; extra == "test"'])
    register("sample-lib", version="3.2")
    register("sample-lib", version="1.5", requires=["six"])
    lock = resolver.resolve(["layers"])
    assert lock["layers"]["url"] == selected["url"]
    assert lock["layers"]["metadata_sha256"] == selected["core-metadata"]["sha256"]
    assert lock["sample-lib"]["version"] == "1.5"
    assert set(lock) == {"layers", "sample-lib", "six"}
    assert len(reads) == 4


def test_explicit_versions_and_canonical_names(index):
    register, _ = index
    register("more-itertools", "1.0", license_line="License: MIT License")
    register("more-itertools", "2.0")
    assert resolver.names(["More_Itertools==1.0", "torch"]) == ["more-itertools", "torch"]
    lock = resolver.resolve(["More_Itertools==1.0"])
    assert lock["more-itertools"]["version"] == "1.0"
    with pytest.raises(ValueError):
        resolver.validate(["more-itertools==2.0"], lock)


@pytest.mark.parametrize("bad", [
    ["../outside"], ["file:///x"], ["source @ https://example.com"], ["--index-url"], ["pkg[extra]"],
    ['pkg; sys_platform == "win32"'], ["x===1"], ["x>=1"], ["x==1.*"], ["x==0.dev0"], ["x\n"],
    ["a.b", "a_b"], ["pkg==1", "pkg"], ["a" * 98], ["x"] * 13, [None], [1], None, "x",
])
def test_bad_requests_before_network(index, bad):
    _, reads = index
    with pytest.raises(ValueError):
        resolver.resolve(bad)
    assert not reads


@pytest.mark.parametrize("change", [
    {"yanked": True}, {"hashes": {}}, {"core-metadata": None}, {"size": 0}, {"size": True},
    {"size": 128 * 1024**2 + 1}, {"filename": "layers.tar.gz"}, {"url": "https://example.org/x.whl"},
    {"url": BASE + "../layers-1.2-py3-none-any.whl"}, {"url": BASE + "layers-1.2-py3-none-any.whl?key=abc"},
    {"url": BASE + "layers-1.2-py3-none-any.whl#x"},
])
def test_reject_unverified_or_unsafe_file_before_sidecar(index, change):
    register, reads = index
    register().update(change)
    with pytest.raises(ValueError):
        resolver.resolve(["layers"])
    assert reads == ["https://pypi.org/simple/layers/"]


@pytest.mark.parametrize("line", ["License: UNKNOWN", "", "License-Expression: LicenseRef-Proprietary",
                                  "License: MIT\nLicense: BSD", "License-Expression: Invalid-1.0",
                                  "License-Expression: MIT\nLicense: BSD-3-Clause",
                                  "Classifier: License :: OSI Approved :: MIT License\nClassifier: License :: Other"])
def test_unknown_or_ambiguous_license(index, line):
    register, _ = index
    register(license_line=line)
    with pytest.raises(ValueError):
        resolver.resolve(["layers"])


@pytest.mark.parametrize("requirement", [
    "torch<1", "numpy>10", "other[extra]", "other @ https://example.com/x.whl",
    'other; platform_release == "ignored"', "not valid",
])
def test_fail_on_unsupported_or_incompatible_dependency(index, requirement):
    register, _ = index
    register(requires=[requirement])
    with pytest.raises(ValueError):
        resolver.resolve(["layers"])


def test_hash_and_metadata_binding(index):
    register, _ = index
    item = register(extra="Name: other")
    with pytest.raises(ValueError, match="Inconsistent"):
        resolver.resolve(["layers"])
    item["core-metadata"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="hash"):
        resolver.resolve(["layers"])


def test_pinned_conflict_before_new_resolution(index):
    _, reads = index
    with pytest.raises(ValueError, match="conflicts"):
        resolver.resolve(["einops", "torch==1.0"])
    assert not reads


def test_lock_closure_and_version_recheck(index):
    register, reads = index
    register(requires=["six", "child>=1.2", "numpy"])
    register("child", "1.2")
    lock = resolver.resolve(["layers"])
    reads.clear()

    def invalid(name, **kwargs):
        changed = deepcopy(lock)
        changed[name].update(kwargs)
        with pytest.raises(ValueError):
            resolver.validate(["layers"], changed)

    invalid("child", url=BASE + "wrong-1.2-py3-none-any.whl")
    invalid("child", url=BASE + "child-1.2-cp312-cp312-win_amd64.whl")
    invalid("child", metadata_sha256="unknown")
    invalid("child", source="http://example.org")
    invalid("child", license="LicenseRef-Proprietary")
    invalid("child", url=BASE + "child-1.0-py3-none-any.whl", version="1.0",
            source="https://pypi.org/project/child/1.0/")
    invalid("layers", requires=["six"])
    invalid("numpy", sha256="f" * 64)
    with pytest.raises(ValueError):
        resolver.validate(["layers"], dict(lock, unrequested={}))
    del lock["six"]
    with pytest.raises(ValueError):
        resolver.validate(["layers"], lock)
    assert reads == []


def test_bounded_dynamic_graph(index):
    register, reads = index
    for i in range(14):
        register(f"p{i}", requires=[f"p{i+1}"])
    with pytest.raises(ValueError, match="Too many"):
        resolver.resolve(["p0"])
    assert len(reads) == 24


def test_read_does_not_follow_redirect_or_exceed_metadata_limit(monkeypatch):
    class Stream:
        status = 200

        def open(self, req, timeout):
            assert timeout > 0
            self.geturl = req.get_full_url
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read1(self, size):
            return b"x" * size

    monkeypatch.setattr(resolver, "build_opener", lambda *args: Stream())
    with pytest.raises(ValueError, match="exceeded"):
        resolver._read(BASE + "layers.whl.metadata", monotonic() + 5)
    with pytest.raises(ValueError, match="redirect"):
        resolver._NoRedirect().redirect_request(None, None, 302, "", {}, "https://invalid.example")
