"""Exercise environment approval and integrity offline, without WSL, pip, or a GPU."""

from hashlib import sha256
import json
import math
import re
from unittest.mock import Mock, call

import pytest

from agentic_research import experiment_environment as env
from agentic_research import linux_environment as linux


CPU = dict(packages=["numpy"], device="cpu", dataset=None, model=None, rationale="Fit paired curves")
GPU = dict(packages=["torch", "transformers"], device="cuda", dataset="shakespeare", model="gpt2",
           rationale="Measure attention on held-out passages")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network or process invocation")

    monkeypatch.setattr(env, "run_process", forbidden)
    monkeypatch.setattr(linux, "build_opener", forbidden)
    monkeypatch.setattr(linux, "subprocess", Mock(run=forbidden))
    monkeypatch.setattr(env.data, "acquire", Mock())


def test_catalog_resolves_only_selected_transitive_wheels_and_accounts_for_downloads():
    catalog = env.catalog()
    assert "files" not in catalog["models"]["gpt2"]
    assert "files" not in catalog["datasets"]["shakespeare"]
    assert set(linux.wheels(["numpy"])) == {"numpy"}
    assert env.select(dict(GPU, packages=["transformers", "torch"])) == GPU
    lock = linux.wheels(GPU["packages"])
    assert {"torch", "transformers", "tokenizers", "numpy"} <= lock.keys()
    assert "pandas" not in lock
    for wheel in linux.wheels(list(catalog["packages"])).values():
        assert wheel["url"].startswith("https://files.pythonhosted.org/packages/")
        assert wheel["url"].endswith(".whl") and wheel["version"] and wheel["bytes"] > 0
        assert re.fullmatch("[0-9a-f]{64}", wheel["sha256"])
    approved = env.resources(GPU)
    assert approved["packages"] == [f"{p}=={catalog['packages'][p]}" for p in GPU["packages"]]
    files = [linux._BWRAP, *lock.values(), *approved["model"]["files"], *approved["dataset"]["files"]]
    assert approved["download_mb"] == math.ceil(sum(f["bytes"] for f in files) / 1_000_000)


@pytest.mark.parametrize("packages", [
    "numpy", ["torch==2.0"], ["../wheel.whl"], ["https://example.org/package.whl"],
    ["--index-url"], ["tokenizers"],
])
def test_reject_unapproved_packages_at_both_boundaries(packages):
    with pytest.raises(ValueError):
        env.resources(dict(CPU, packages=packages))
    with pytest.raises(ValueError):
        linux.wheels(packages)


@pytest.mark.parametrize("change", [
    dict(packages=["numpy", "numpy"]), dict(device="cuda"), dict(device="tpu"),
    dict(model="gpt2", packages=["torch"]), dict(model="../gpt2"), dict(dataset="file:///tmp/data"),
    dict(dataset=[]), dict(rationale=" "), dict(rationale="x" * 1501), dict(model_dir="other"),
])
def test_reject_unapproved_environment_fields_and_combinations(change):
    with pytest.raises(ValueError):
        env.resources(dict(CPU, **change))


def test_changed_transitive_hash_cancels_approval_before_acquisition(monkeypatch, tmp_path):
    approved = env.resources(GPU)
    lock = linux.wheels(GPU["packages"])
    lock["tokenizers"]["sha256"] = "0" * 64
    monkeypatch.setattr(linux, "wheels", lambda packages: lock)
    with pytest.raises(ValueError, match="approval"):
        env.provision(tmp_path, GPU, approved, print)
    env.data.acquire.assert_not_called()


def probe(spec, **overrides):
    versions = env.catalog()["packages"]
    result = dict(packages={p: versions[p] for p in spec["packages"]}, python="3.10.12",
                  gpu="Test GPU" if spec["device"] == "cuda" else None)
    result.update(overrides)
    return dict(ok=True, stdout=json.dumps(result), gpu=result["gpu"])


@pytest.mark.parametrize("spec", [CPU, GPU])
def test_provision_probe_and_run_use_only_approved_resources(monkeypatch, tmp_path, spec):
    approved = env.resources(spec)
    measured = dict(ok=True, stdout="{}")
    if spec["device"] == "cuda":
        measured.update(gpu="Test GPU", peak_bytes=1024)
    worker = Mock(side_effect=[dict(installed="a" * 64), probe(spec), measured])
    monkeypatch.setattr(env, "_worker", worker)
    events = []
    runtime = env.provision(tmp_path, spec, approved, events.append)
    acquired = [call(kind + "s", spec[kind], tmp_path / spec[kind], events.append)
                for kind in ("dataset", "model") if spec[kind]]
    assert env.data.acquire.call_args_list == acquired
    assert runtime["backend"] == "bubblewrap" and runtime["device"] == spec["device"]
    assert runtime["dataset_unit"] == (approved["dataset"] or {}).get("unit")
    inputs = dict(records=["A passage"], seeds=[17])
    result = env.run_program("print('{}')", inputs, runtime)
    assert result.get("gpu") == ("Test GPU" if spec["device"] == "cuda" else None)
    install, check, run = worker.call_args_list
    assert [c.args[0] for c in (install, check, run)] == ["install", "run", "run"]
    assert check.kwargs["source"] == env._PROBE
    assert run.kwargs["inputs"] == inputs and run.kwargs["source"] == "print('{}')"
    assert run.kwargs["installed"] == check.kwargs["installed"] == "a" * 64
    for op in (install, check, run):
        assert op.kwargs["packages"] == spec["packages"] and op.kwargs["device"] == spec["device"]
        assert op.kwargs["model_files"] == (approved["model"] or {}).get("files")
    assert "model_dir" not in run.kwargs
    with pytest.raises(ValueError, match="bounds"):
        env.run_program("试" * (linux.LIMITS["source_bytes"] // 3 + 1), inputs, runtime)
    with pytest.raises(ValueError, match="bounds"):
        env.run_program("pass", {"text": "x" * linux.LIMITS["input_bytes"]}, runtime)
    with pytest.raises(ValueError, match="policy"):
        env.run_program("pass", inputs, dict(runtime, limits={}))
    assert worker.call_count == 3


def test_probe_cannot_substitute_for_execution_evidence(monkeypatch, tmp_path):
    worker = Mock(side_effect=[dict(installed="a" * 64), probe(GPU), dict(ok=False, error="exit"),
                               dict(ok=True, gpu="Other", peak_bytes=100), dict(ok=True, gpu="Test GPU")])
    monkeypatch.setattr(env, "_worker", worker)
    runtime = env.provision(tmp_path, GPU, env.resources(GPU), lambda _: None)
    assert "gpu" not in env.run_program("pass", {}, runtime)
    for _ in range(2):
        with pytest.raises(ValueError, match="GPU"):
            env.run_program("pass", {}, runtime)


@pytest.mark.parametrize("failure", ["acquire", "install", "probe", "gpu", "python", "packages"])
def test_provision_never_substitutes_unapproved_runtime(monkeypatch, tmp_path, failure):
    if failure == "acquire":
        env.data.acquire.side_effect = ValueError("dataset failed")
    install = ValueError("install failed") if failure == "install" else dict(installed="a" * 64)
    overrides = {"gpu": None, "python": "3.12.0", "packages": {"torch": "changed"}}
    check = probe(GPU, **{failure: overrides[failure]}) if failure in overrides else dict(ok=False)
    worker = Mock(side_effect=[install, check])
    monkeypatch.setattr(env, "_worker", worker)
    with pytest.raises(ValueError):
        env.provision(tmp_path, GPU, env.resources(GPU), print)
    assert worker.call_count == {"acquire": 0, "install": 1}.get(failure, 2)


def test_cached_wheel_requires_pinned_origin_size_and_content(tmp_path):
    cached = tmp_path / "sample.whl"
    cached.write_bytes(b"abc")
    item = dict(url="https://files.pythonhosted.org/packages/sample.whl", bytes=3,
                sha256=sha256(b"abc").hexdigest())
    assert linux._fetch(tmp_path, item) == cached
    for url in ("file:///sample.whl", "https://example.org/sample.whl", "http://files.pythonhosted.org/sample.whl"):
        with pytest.raises(ValueError, match="source"):
            linux._fetch(tmp_path, dict(item, url=url))
    for content in (b"abcd", b"xyz"):
        cached.write_bytes(content)
        with pytest.raises(ValueError, match="integrity"):
            linux._fetch(tmp_path, item)


def test_install_uses_only_verified_local_wheels(monkeypatch, tmp_path):
    cache = tmp_path / "wheels"
    cache.mkdir()
    cached = cache / "sample.whl"
    cached.write_bytes(b"abc")
    lock = {"sample": dict(url="https://files.pythonhosted.org/packages/sample.whl", bytes=3,
                           sha256=sha256(b"abc").hexdigest())}
    pip = Mock()
    monkeypatch.setattr(linux.subprocess, "run", pip)
    linux._install(tmp_path, lock)
    args = pip.call_args.args[0]
    assert {"--isolated", "--no-index", "--no-deps", "--only-binary=:all:", str(cached)} <= set(args)
    cached.write_bytes(b"xyz")
    with pytest.raises(ValueError, match="integrity"):
        linux._install(tmp_path, lock)
    pip.assert_called_once()


def test_installed_tree_rejects_paths_and_modified_files(tmp_path):
    for invalid in ("../packages", "A" * 64, "a" * 63, "/" + "a" * 63):
        with pytest.raises(ValueError, match="ID"):
            linux._directory(tmp_path, invalid)
    image = linux._install(tmp_path, {})
    directory = linux._directory(tmp_path, image)
    (directory / "extra.py").write_text("pass", encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        linux._directory(tmp_path, image)


def test_model_cache_verifies_manifest_and_rechecks_content_on_reuse(tmp_path):
    files = env.resources(GPU)["model"]["files"]
    request = dict(model_dir=str(tmp_path), model_files=files)
    for file in files:
        data = file["name"].encode()
        (tmp_path / file["name"]).write_bytes(data)
        file.update(bytes=len(data), sha256=sha256(data).hexdigest())
    cached = linux._model(tmp_path, request, install=True)
    assert linux._model(tmp_path, request, install=False) == cached
    (cached / files[0]["name"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        linux._model(tmp_path, request, install=False)
    files[0]["name"] = "../config.json"
    with pytest.raises(ValueError, match="model files"):
        linux._model(tmp_path, request, install=True)
