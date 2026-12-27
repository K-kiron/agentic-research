"""Offline contracts for the trusted Linux worker. No package install, WSL or GPU needed."""

import json
import subprocess

import pytest

from agentic_research import linux_sandbox as sandbox


@pytest.fixture
def job(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    tool, packages, model = root / "bwrap", root / "packages", root / "model"
    tool.write_bytes(b"fixture")
    packages.mkdir()
    model.mkdir()
    monkeypatch.setattr(sandbox.os, "getuid", lambda: 1000, raising=False)
    return dict(bwrap=tool, packages=packages, model=model, device="cpu", source="print('private')",
                inputs={"seeds": [9], "parameters": {"sample": "hidden"}},
                limits=dict(cpus=2, memory_mb=6144, pids=128, tmpfs_mb=128, timeout_seconds=120,
                            source_bytes=65536, input_bytes=524288, stdout_bytes=65536, stderr_bytes=16384))


def response(**updates):
    record = dict(exit_code=0, stdout='{"observations":[]}', stderr="", error=None)
    return json.dumps(dict(record, **updates)).encode()


def capture(monkeypatch, output):
    seen = []

    def invoke(command, **options):
        seen.append((command, options))
        return subprocess.CompletedProcess(command, 0, output, b"")

    monkeypatch.setattr(sandbox.subprocess, "run", invoke)
    return seen


def test_cpu_uses_separate_scope_and_restricted_files_and_environment(job, monkeypatch):
    seen = capture(monkeypatch, response())
    monkeypatch.setenv("EXPERIMENT_SECRET", "private-test-secret")
    result = sandbox.run(**job)
    assert result["ok"] and result["elapsed_ms"] >= 0
    (command, options), = seen
    assert command[:5] == ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect"]
    assert {"MemoryMax=6144M", "MemorySwapMax=0", "CPUQuota=200%", "TasksMax=128"} <= set(command)
    args = command[command.index(str(job["bwrap"])) + 1:]
    assert {"--unshare-all", "--unshare-user", "--new-session", "--die-with-parent", "--clearenv"} <= set(args)
    assert not {"--bind", "--dev-bind", "--share-net", "/home", "/mnt", "/sys", "/etc"} & set(args)
    assert args[args.index("--uid")+1] == "65534"
    assert args[args.index("--gid")+1] == "65534"
    assert args[args.index("--cap-drop")+1] == "ALL"
    assert args[args.index("--tmpfs")+1] == "/tmp"
    assert {args[i+1] for i, flag in enumerate(args) if flag == "--remount-ro"} == {"/dev", "/"}
    assert {args[i+2] for i, flag in enumerate(args) if flag == "--ro-bind"} == {
        "/packages", "/model", "/usr/lib/x86_64-linux-gnu", "/usr/lib/python3.10", "/usr/bin/python3.10"}
    assert not options.get("shell") and options["cwd"] == "/"
    assert options["timeout"] == 130
    assert set(options["env"]) == {"PATH", "LANG", "XDG_RUNTIME_DIR"}
    assert options["env"]["XDG_RUNTIME_DIR"] == "/run/user/1000"
    assert all(value not in str(command) for value in ("private-test-secret", job["source"], "hidden"))
    packet = json.loads(options["input"])
    assert packet["source"] == job["source"] and json.loads(packet["inputs"]) == job["inputs"]
    assert packet["limits"] == job["limits"]
    assert "gpu" not in result and "peak_bytes" not in result


def test_cuda_uses_only_the_selected_device_and_reports_measured_allocation(job, monkeypatch):
    diagnostic = '\nsandbox-cuda {"gpu":"example device","peak_bytes":16384}\n'
    seen = capture(monkeypatch, response(stderr="trace\n" + diagnostic))
    record = sandbox.run(**dict(job, model=None, device="cuda"))
    assert record["ok"] and record["gpu"] == "example device" and record["peak_bytes"] == 16384
    assert record["stderr"].endswith(diagnostic)
    command = seen[0][0]
    assert "/model" not in command
    assert command[command.index("CUDA_VISIBLE_DEVICES")+1] == "0"
    assert [command[i+1:i+3] for i, arg in enumerate(command) if arg == "--dev-bind"] == [["/dev/dxg", "/dev/dxg"]]
    assert {"/usr/lib/wsl/lib", "/usr/lib/wsl/drivers"} <= set(command)


@pytest.mark.parametrize("proof", [
    "", "device found", '\nsandbox-cuda {"gpu":"idle","peak_bytes":0}\n',
    '\nsandbox-cuda {"gpu":"","peak_bytes":4}\n', '\nsandbox-cuda {"gpu":"example","peak_bytes":true}\n',
])
def test_missing_allocation_evidence_fails_a_successful_cuda_exit(job, monkeypatch, proof):
    capture(monkeypatch, response(stderr=proof))
    record = sandbox.run(**dict(job, device="cuda"))
    assert not record["ok"] and record["error"] == "cuda_unused"
    assert record["exit_code"] == 0 and "gpu" not in record


@pytest.mark.parametrize("reason,code", [
    ("timeout", -9), ("exit", 1), ("output_limit", -9), ("temporary_limit", 0), ("cuda_unused", 0),
])
def test_program_failures_preserve_actual_diagnostics(job, monkeypatch, reason, code):
    capture(monkeypatch, response(stderr="diagnostic", error=reason, exit_code=code))
    record = sandbox.run(**dict(job, device="cuda"))
    assert not record["ok"] and record["error"] == reason
    assert record["exit_code"] == code and record["stderr"] == "diagnostic"


@pytest.mark.parametrize("data", [
    b"undefined", b"{}", b"[]", response(exit_code=1), response(exit_code=False),
    response(error="exit"), response(error="unknown"), response(other=True), response(stdout=0),
    response(stdout="x"*65537), response(stderr="é"*8193),
])
def test_invalid_supervisor_response_is_an_infrastructure_failure(job, monkeypatch, data):
    capture(monkeypatch, data)
    with pytest.raises(ValueError):
        sandbox.run(**job)


@pytest.mark.parametrize("failure", ["timeout", "missing", "unconfirmed"])
def test_failed_setup_never_runs_another_command(job, monkeypatch, failure):
    commands = []

    def fail(command, **options):
        commands.append(command)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, options["timeout"])
        if failure == "missing":
            raise FileNotFoundError
        return subprocess.CompletedProcess(command, 5, response(), b"private diagnostic")

    monkeypatch.setattr(sandbox.subprocess, "run", fail)
    with pytest.raises(ValueError) as error:
        sandbox.run(**job)
    assert len(commands) == 1 and "private" not in str(error.value)


@pytest.mark.parametrize("invalid", [
    {"device": "auto"}, {"source": " "}, {"source": "é"*32769}, {"limits": {}},
    {"inputs": {"x": "a"*524288}}, {"inputs": {"x": float("nan")}},
])
def test_invalid_inputs_fail_before_launch(job, monkeypatch, invalid):
    seen = capture(monkeypatch, response())
    with pytest.raises(ValueError):
        sandbox.run(**dict(job, **invalid))
    assert not seen


def test_only_present_provisioned_paths_are_allowed(job, monkeypatch, tmp_path):
    seen = capture(monkeypatch, response())
    for field in ("bwrap", "packages", "model"):
        with pytest.raises(ValueError):
            sandbox.run(**dict(job, **{field: tmp_path / "missing"}))
    assert not seen
