"""Local CLI doubles only. These tests never run Docker or model code."""

import json
from pathlib import Path
import re

import pytest

from agentic_research import isolated_runner as runner


_CONTAINER = "1" * 64
_IMAGE = "sha256:" + "c" * 64


@pytest.fixture
def docker(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("API_KEY", "fixture-secret")
    monkeypatch.setenv("HTTP_PROXY", "fixture-proxy")
    monkeypatch.setenv("DOCKER_CONFIG", "fixture-credentials")
    monkeypatch.setattr(runner.shutil, "which", lambda name: "/test/docker.exe")
    state = dict(endpoint="npipe:////./pipe/dockerDesktopLinuxEngine", calls=[], inputs=[], fail=None,
                 info=dict(OSType="linux", ID="engine", CpuCfsQuota=True, MemoryLimit=True,
                           SwapLimit=True, PidsLimit=True, SecurityOptions=["name=seccomp,profile=unconfined"]),
                 image=dict(Id=_IMAGE, Os="linux", Config={"Env": ["LANG=C.UTF-8", "PATH=/usr/bin"]}),
                 response=dict(exit_code=0, error=None, stdout="result\n", stderr="note\n"))

    def invoke(argv, cwd, timeout, stdin, *, env):
        assert "API_KEY" not in env and "HTTP_PROXY" not in env
        assert argv[0] == "/test/docker.exe" and timeout > 0
        if argv[1] == "context":
            cmd = argv[1:]
            assert cmd[:2] == ["context", "inspect"]
        else:
            assert argv[1:5] == ["--config", str(cwd), "--host", state["endpoint"]]
            assert not ({"DOCKER_CONFIG", "DOCKER_HOST", "DOCKER_CONTEXT"} & env.keys())
            cmd = argv[5:]
        state["calls"].append(cmd)
        if cmd[0] == "start":
            assert cmd == ["start", "--attach", "--interactive", _CONTAINER]
            state["inputs"].append(json.loads(stdin))
        else:
            assert stdin is None
        if state.get("timeout") == cmd[0]:
            raise TimeoutError()
        if state["fail"] == cmd[0]:
            return dict(returncode=1, stderr="fixture-secret", stdout="")
        if cmd[0] == "create":
            state["dir"] = cwd
            state["policy"] = json.loads((Path(cwd) / "policy.json").read_text(encoding="ascii"))
        if cmd[0] == "image":
            assert cmd[1] == "inspect" and cmd[-1] == "python:3.11-slim"
        value = {"context": state["endpoint"], "info": json.dumps(state["info"]),
                 "image": json.dumps(state["image"]), "create": _CONTAINER, "rm": _CONTAINER,
                 "ps": state.get("orphan", ""),
                 "start": json.dumps(state["response"])}[cmd[0]]
        return dict(returncode=0, stdout=value + "\n", stderr="")

    monkeypatch.setattr(runner, "run_process", invoke)
    return state


def test_docker_create_pins_image_and_policy_without_host_data(docker):
    runtime = runner.inspect_runtime()
    assert runtime == json.loads(json.dumps(runner.inspect_runtime()))
    assert runtime["image_id"] == _IMAGE
    assert "fixture" not in json.dumps(runtime) and docker["endpoint"] not in json.dumps(runtime)
    source = 'import json,sys\nprint("not on command line",json.load(sys.stdin))'
    inputs = {"text": "中文 with 'quotes' and $variable"}
    for _ in range(2):
        result = runner.run_program(source, inputs, runtime)
        assert result["ok"] and result["exit_code"] == 0
        assert result["stdout"] == "result\n" and result["stderr"] == "note\n"
        assert result["elapsed_ms"] >= 0
        packet = docker["inputs"][-1]
        assert packet["source"] == source and json.loads(packet["stdin"]) == inputs
        assert packet["limits"] == runtime["limits"]
        assert not docker["dir"].exists()
        create, start, remove = docker["calls"][-3:]
        assert _IMAGE in create and runner.IMAGE not in create
        assert "not on command line" not in str(create) and "quotes" not in str(create)
        assert {"--pull=never", "--read-only", "--network=none", "--cap-drop=ALL", "--ipc=none",
                "--user=65534:65534", "--memory=256m", "--memory-swap=256m", "--pids-limit=32",
                "--cpus=1", "--security-opt=no-new-privileges=true", "--security-opt=seccomp=policy.json",
                "--no-healthcheck", "--log-driver=none"} <= set(create)
        assert not any(arg.startswith(("--privileged", "--volume", "--mount", "-v", "--device"))
                       for arg in create)
        assert any(arg.startswith("--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m") for arg in create)
        assert remove == ["rm", "--force", _CONTAINER]
        assert docker["policy"]["defaultAction"] == "SCMP_ACT_ERRNO"
        allowed = {name for rule in docker["policy"]["syscalls"] if rule["action"] == "SCMP_ACT_ALLOW"
                   for name in rule["names"]}
        assert not {"mount", "unshare", "ptrace", "socket", "connect", "bpf"} & allowed
    names = [c[c.index("--name") + 1] for c in docker["calls"] if c[0] == "create"]
    assert len(set(names)) == 2 and all(re.fullmatch("research-[a-f0-9]{32}", n) for n in names)


@pytest.mark.parametrize("endpoint", [
    "tcp://localhost:2375", "ssh://worker", "npipe:////remote/pipe/docker", "unix://remote/sock", "",
])
def test_remote_context_rejected_before_engine_call(docker, endpoint):
    docker["endpoint"] = endpoint
    with pytest.raises(ValueError, match="local Docker"):
        runner.inspect_runtime()
    assert [cmd[0] for cmd in docker["calls"]] == ["context"]


def test_remote_override_and_missing_cli_fail_closed(docker, monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote:2376")
    with pytest.raises(ValueError, match="local Docker"):
        runner.inspect_runtime()
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="unavailable"):
        runner.inspect_runtime()
    assert not docker["calls"]


@pytest.mark.parametrize("field", ["CpuCfsQuota", "MemoryLimit", "SwapLimit", "PidsLimit", "OSType"])
def test_unsupported_engine_rejected(docker, field):
    docker["info"][field] = False
    with pytest.raises(ValueError, match="Linux"):
        runner.inspect_runtime()
    assert docker["calls"][-1][0] == "info"


@pytest.mark.parametrize("change", ["engine", "image", "limits", "policy", "volumes", "platform", "env"])
def test_changed_runtime_or_unsupported_image_refused_before_create(docker, change):
    docker["endpoint"] = "unix:///var/run/docker.sock"
    runtime = runner.inspect_runtime()
    if change == "engine":
        docker["info"]["ID"] = "another"
    if change == "image":
        docker["image"]["Id"] = "sha256:" + "a" * 64
    if change == "limits":
        runtime["limits"]["cpus"] *= 2
    if change == "policy":
        runtime["policy"] = ""
    if change == "volumes":
        docker["image"]["Config"]["Volumes"] = {"/work": {}}
    if change == "platform":
        docker["image"]["Os"] = "windows"
    if change == "env":
        docker["image"]["Config"]["Env"].append("LD_PRELOAD=/unknown")
    with pytest.raises(ValueError):
        runner.run_program("pass", {}, runtime)
    assert all(cmd[0] not in {"create", "start"} for cmd in docker["calls"])


@pytest.mark.parametrize(("problem", "code"), [("exit", 1), ("timeout", None), ("output_limit", None)])
def test_program_failures_keep_diagnostics_and_force_cleanup(docker, problem, code):
    docker["response"].update(error=problem, exit_code=code, stderr="line 5")
    result = runner.run_program("pass", {}, runner.inspect_runtime())
    assert not result["ok"] and result["stderr"] == "line 5" and result["error"] == problem
    assert docker["calls"][-1] == ["rm", "--force", _CONTAINER]


@pytest.mark.parametrize("stage", ["info", "image", "create", "start", "rm"])
def test_infrastructure_errors_are_not_repairable_program_failures(docker, stage):
    runtime = runner.inspect_runtime()
    docker["fail"] = stage
    with pytest.raises(ValueError) as error:
        runner.run_program("pass", {}, runtime)
    assert "fixture-secret" not in str(error.value)
    assert sum(c[0] == "start" for c in docker["calls"]) == int(stage in {"start", "rm"})
    if stage in {"start", "rm"}:
        assert docker["calls"][-1] == ["rm", "--force", _CONTAINER]


@pytest.mark.parametrize("orphan", ["", "2" * 64, "not-an-id", "2" * 64 + "\n" + "3" * 64])
def test_create_timeout_limits_cleanup_to_owned_id(docker, orphan):
    docker.update(timeout="create", orphan=orphan)
    with pytest.raises(ValueError):
        runner.run_program("pass", {}, runner.inspect_runtime())
    created, lookup = [cmd for cmd in docker["calls"] if cmd[0] in {"create", "ps"}]
    name = created[created.index("--name") + 1]
    assert "research.runner=" + name in created
    assert "label=research.runner=" + name in lookup and f"name=^/{name}$" in lookup
    assert not any(c[0] == "start" for c in docker["calls"])
    removed = [c for c in docker["calls"] if c[0] == "rm"]
    assert removed == ([["rm", "--force", orphan]] if orphan == "2" * 64 else [])


def test_outer_docker_timeout_still_cleans_up(docker):
    docker["timeout"] = "start"
    with pytest.raises(ValueError, match="confirmed"):
        runner.run_program("pass", {}, runner.inspect_runtime())
    assert docker["calls"][-1] == ["rm", "--force", _CONTAINER]


@pytest.mark.parametrize("invalid", [
    dict(stdout=65536), dict(stderr="x" * 16385), dict(exit_code=1), dict(exit_code=False),
    dict(stdout="界" * 22000),
    dict(error="exit"), dict(error="infrastructure"), dict(unexpected="value"),
])
def test_invalid_records_fail_closed_and_release_container(docker, invalid):
    docker["response"].update(invalid)
    with pytest.raises(ValueError):
        runner.run_program("pass", {}, runner.inspect_runtime())
    assert docker["calls"][-1] == ["rm", "--force", _CONTAINER]


def test_input_limits_are_in_utf8_bytes_before_dispatch(docker):
    for source, inputs in [(" ", {}), ("界" * 22000, {}), ("pass", {"t": "界" * 180000}),
                           ("pass", {"x": float("nan")})]:
        with pytest.raises(ValueError):
            runner.run_program(source, inputs, {})
    assert not docker["calls"]
