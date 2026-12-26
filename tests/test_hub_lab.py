"""Run the offline application through discovery, permission, provisioning and sealing."""

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_isolated_lab import advance, command, lab, resume  # noqa: F401

from agentic_research import experiment_environment as local, hub_environment, hub_resources as hub
from agentic_research import isolated_runner, wheel_install, wheel_resolver as resolver


@pytest.fixture
def provider(monkeypatch):
    calls = dict(downloads=[], installs=[], sent=[], searches=[], results=True, count=19, license="mit")
    model = {"config.json": b"{}", "tokenizer.json": b"{}", "model.safetensors": b"weights"}
    rev = "f" * 40

    def inspect(kind, repo, revision):
        files = model if kind == "models" else {
            "part/eval.txt": "".join(str(i).zfill(768) for i in range(calls["count"])).encode()}
        item = hub._common(kind, repo, revision, calls["license"], "SampleModel" if kind == "models" else None)
        rows = {}
        for name, raw in files.items():
            root = item["source"].split("/tree/")[0]
            entry = hub._file(root, revision, name, len(raw), {"sha256": hashlib.sha256(raw).hexdigest()})
            rows[name] = entry
            calls[entry["url"]] = raw
        return item, rows

    def metadata(route):
        calls["searches"].append(route)
        repo = "test/tiny" if route.startswith("models") else "demo/stories"
        if not calls["results"]:
            return []
        return [dict(id=repo, sha=rev, private=False, disabled=False, gated=False)]

    def download(item, path, emit):
        calls["downloads"].append(item["name"])
        path.write_bytes(calls[item["url"]])

    def wheel(name, spec, deadline):
        url = "https://files.pythonhosted.org/packages/aa/bb/" + "a"*60 + "/extra_pkg-1.0-py3-none-any.whl"
        return dict(version="1.0", bytes=900, url=url, sha256="c"*64, metadata_sha256="b"*64, requires=[],
                    source="https://pypi.org/project/extra-pkg/1.0/", constraints={}, license="MIT")

    def worker(operation, **kw):
        assert kw["hub"] is True
        if operation == "install":
            calls["installs"].append(kw)
            assert not set(kw["extra"]).intersection(kw["bundled"])
            assert list(kw["extra"]) == ["extra-pkg"]
            return dict(installed="d"*64)
        if kw["source"] == hub_environment._PROBE:
            assert kw["inputs"]["architecture"] == "SampleModel"
            expected = resolver.resolve(["torch", "transformers", "extra-pkg"])
            proof = dict(packages={k: v["version"] for k, v in expected.items()}, gpu=None, python="3.10.12")
            return dict(ok=True, stdout=json.dumps(proof))
        calls["sent"].append(kw["inputs"]["records"])
        return isolated_runner.run_program(kw["source"], kw["inputs"], {"image_id": "local"})

    monkeypatch.setattr(hub, "_inspect", inspect)
    monkeypatch.setattr(hub, "_metadata", metadata)
    monkeypatch.setattr(hub.data, "_download", download)
    monkeypatch.setattr(resolver, "_wheel", wheel)
    monkeypatch.setattr(resolver, "_metadata", lambda *args: None)
    monkeypatch.setattr(local, "_worker", worker)
    return calls


@pytest.mark.parametrize("lab", ["hub"], indirect=True)
def test_approved_hub_evidence_survives_restart_and_seal(lab, provider):  # noqa: F811
    project, log = lab
    project.advance()
    assert not provider["searches"]
    project = resume(project)
    state = advance(project)
    assert state["phase"] == "resources" and len(provider["searches"]) == 2
    assert state["resources"]["wheels"]["extra-pkg"]["version"] == "1.0"
    assert state["resources"]["bundled_licenses"]["torch"]["license"]
    assert not provider["downloads"] and not provider["installs"]
    with pytest.raises(ValueError):
        command(project, "pilot")
    command(project, "provision", reason="approved for local use")
    project = resume(project)
    assert advance(project)["phase"] == "protocol"
    assert len(provider["downloads"]) == 4 and len(provider["installs"]) == 1 and not log["runs"]
    assert log["calls"][-1]["runtime"]["architecture"] == "SampleModel"
    assert "records" not in log["calls"][-1]
    command(project, "pilot")
    assert advance(project)["phase"] == "lock"
    command(project, "seal")
    project = resume(project)
    result = advance(project)["result"]
    assert result["verdict"] == "supported"
    dev, final = provider["sent"]
    assert not set(dev).intersection(final) and len(dev) == len(final) == 8
    assert len(provider["searches"]) == 2 and len(provider["installs"]) == 1
    assert log["calls"][-1]["pi_feedback"][-1]["action"] == "seal"
    with pytest.raises(ValueError):
        command(project, "seal")
    command(project, "finish")
    advance(project)
    assert "review/lab/registry-1.json" in project.reports()
    assert project.study.audit()["ok"]


@pytest.mark.parametrize("lab", ["hub"], indirect=True)
def test_changed_license_rejected_even_after_approval(lab, provider):  # noqa: F811
    project, _ = lab
    assert advance(project)["phase"] == "resources"
    command(project, "provision")
    provider["license"] = "apache-2.0"
    assert advance(project)["phase"] == "resources"
    assert not provider["downloads"] and not provider["installs"]
    command(project, "redesign", reason="verify new terms")
    result = advance(project)
    assert result["version"] == 2 and result["resources"]["dataset"]["license"] == "apache-2.0"


@pytest.mark.parametrize("lab", ["hub"], indirect=True)
@pytest.mark.parametrize("failure", ["empty", "unlisted", "missing-data", "policy"])
def test_search_and_preflight_failures_return_to_pi(lab, provider, failure, monkeypatch):  # noqa: F811
    project, log = lab
    if failure == "empty":
        provider["results"] = False
    if failure == "unlisted":
        log["select"] = "not-in/search"
    if failure == "missing-data":
        provider["count"] = 2
    result = advance(project)
    if failure == "policy":
        monkeypatch.setattr(hub_environment, "_policy", lambda: "different")
        with pytest.raises(ValueError):
            command(project, "provision")
        assert not provider["downloads"]
    else:
        if failure == "missing-data":
            command(project, "provision")
            result = advance(project)
        else:
            assert result["round"] == 2 and not provider["downloads"]
        assert result["phase"] == "blocked"
        assert project.store.snapshot()["decision"]["kind"] == "lab"
    assert not log["runs"]


@pytest.mark.parametrize("entry", ["../file", "/absolute", "bad\\file", "x.pth", "sitecustomize.py",
                                   "lib.data/scripts/exec", "sample.pyc", "bin/setup", "bad.dist-info/METADATA"])
def test_dynamic_install_rejects_unsafe_entries(tmp_path, entry):
    wheel = tmp_path / "pkg.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("pkg-1.dist-info/METADATA", b"meta")
        archive.writestr(entry.replace("\\", "~"), "pass")
    # The Windows ZIP writer normalizes backslashes. Inject the literal archive
    # name in both headers just as it would arrive from a different platform.
    if "\\" in entry:
        wheel.write_bytes(wheel.read_bytes().replace(b"bad~file", b"bad\\file"))
    item = dict(metadata_sha256=hashlib.sha256(b"meta").hexdigest(), version="1")
    with pytest.raises(ValueError):
        wheel_install.install(tmp_path, {"pkg": (item, wheel)})


def test_flat_wheel_is_data_and_cannot_override_existing_modules(tmp_path):
    wheel = tmp_path / "pkg.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("pkg-1.dist-info/METADATA", b"meta")
        archive.writestr("pkg/__init__.py", "raise RuntimeError")
    item = dict(metadata_sha256=hashlib.sha256(b"meta").hexdigest(), version="1")
    wheel_install.install(tmp_path, {"pkg": (item, wheel)})
    assert (tmp_path / "pkg/__init__.py").is_file()
    with pytest.raises(ValueError, match="collides"):
        wheel_install.install(tmp_path, {"pkg": (item, wheel)})
    with pytest.raises(ValueError, match="metadata"):
        wheel_install.install(Path(tmp_path / "staging"), {"pkg": (dict(item, metadata_sha256="d"*64), wheel)})
