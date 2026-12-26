"""PI-reviewed catalog selection, acquisition and dispatch to a rootless Linux worker."""

from hashlib import sha256
import json
import math
import os
from pathlib import Path, PureWindowsPath
import sys

from . import experiment_data as data
from . import linux_environment as linux
from .contracts import shape
from .process import run_process
from .workspace_lab import digest


def catalog():
    lock = linux.wheels(list(linux.PACKAGES))
    items = data.catalog()
    return dict(packages={name: lock[name]["version"] for name in linux.PACKAGES},
                devices=["cpu", "cuda"], **{kind: {name: {k: v for k, v in item.items() if k != "files"}
                                                 for name, item in entries.items()} for kind, entries in items.items()})


def select(answer):
    shape(answer, ("packages", "model", "dataset", "device", "rationale"), "experiment environment")
    packages = answer["packages"]
    if (not isinstance(packages, list) or not all(p in linux.PACKAGES for p in packages)
            or len(set(packages)) != len(packages)):
        raise ValueError("Unsupported or duplicate packages")
    items = data.catalog()
    for key in ("model", "dataset"):
        name = answer[key]
        if name is not None and (not isinstance(name, str) or name not in items[key + "s"]):
            raise ValueError("Unknown resource")
    if answer["model"] and not {"torch", "transformers"} <= set(packages):
        raise ValueError("The language model requires torch and transformers")
    if answer["device"] not in ("cpu", "cuda") or (answer["device"] == "cuda" and "torch" not in packages):
        raise ValueError("CUDA requires torch")
    why = answer["rationale"]
    if not isinstance(why, str) or not why.strip() or len(why) > 1500:
        raise ValueError("Explain the environment choice")
    return dict(answer, packages=sorted(packages))


def _policy():
    return digest({name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                   for name in ("linux_sandbox.py", "linux_environment.py", "experiment_environment.py")})


def resources(environment):
    spec = select(environment)
    items = data.catalog()
    dataset = items["datasets"].get(spec["dataset"])
    model = items["models"].get(spec["model"])
    wheels = linux.wheels(spec["packages"])
    total = sum(x["bytes"] for x in wheels.values()) + sum(
        x["bytes"] for item in (dataset, model) if item for x in item["files"])
    return dict(dataset=dataset, model=model, download_mb=math.ceil((total + linux._BWRAP["bytes"]) / 1e6),
                packages=[f"{name}=={wheels[name]['version']}" for name in spec["packages"]],
                limits=linux.LIMITS.copy(), lock=digest(wheels), policy=_policy())


def _linux_path(path):
    if os.name != "nt":
        return str(path)
    win = PureWindowsPath(path)
    if not win.is_absolute() or len(win.drive) != 2 or not win.drive[0].isalpha():
        raise ValueError("WSL requires a local drive path")
    return f"/mnt/{win.drive[0].lower()}/" + "/".join(win.parts[1:])


def _worker(operation, **values):
    # Only the installed, trusted worker is a command. Programs and records are JSON on stdin.
    argv = ["/usr/bin/python3", "-I", "-S", _linux_path(Path(linux.__file__).resolve())]
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "SYSTEMROOT", "WINDIR", "USERPROFILE",
                                     "APPDATA", "LOCALAPPDATA", "TEMP", "TMP") if k in os.environ}
    if os.name == "nt":
        argv = [str(Path(os.environ["SYSTEMROOT"]) / "System32/wsl.exe"), "-d", "Ubuntu", "--exec", *argv]
    elif not sys.platform.startswith("linux"):
        raise ValueError("Linux or WSL Ubuntu required")
    body = json.dumps(dict(operation=operation, **values), allow_nan=False)
    try:
        result = run_process(argv, Path(__file__).resolve().parent, 2400 if operation == "install" else 300,
                             body, env=env)
        record = json.loads(result["stdout"])
    except (OSError, ValueError, RuntimeError, TimeoutError):
        raise ValueError("Linux worker unavailable or exceeded limits") from None
    if result["returncode"] or not isinstance(record, dict) or "failed" in record:
        raise ValueError("Unconfirmed Linux operation")
    return record


_PROBE = """import json, sys, importlib, importlib.metadata
request = json.load(sys.stdin)
versions = {}
for name in request['packages']:
    importlib.import_module(name.replace('scikit-learn','sklearn'))
    versions[name] = importlib.metadata.version(name)
gpu = None
if request['device'] == 'cuda':
    import torch
    assert torch.cuda.is_available()
    assert torch.tensor([2., 3.], device='cuda').square().sum().item() == 13
    gpu = torch.cuda.get_device_name(0)
print(json.dumps(dict(gpu=gpu, python=sys.version.split()[0], packages=versions)))
"""


def _args(spec, prepared):
    return dict(packages=spec["packages"], model_files=(prepared["model"] or {}).get("files"),
                device=spec["device"])


def provision(directory, spec, approved, emit):
    if resources(spec) != approved:
        raise ValueError("Catalog changed after approval")
    for key in ("dataset", "model"):
        if name := spec[key]:
            emit(f"正在核验 {approved[key]['title']} 的来源与内容")
            data.acquire(key + "s", name, directory / name, emit)
    args = _args(spec, approved)
    model_dir = _linux_path(directory / spec["model"]) if spec["model"] else None
    emit("正在校验二进制包并离线安装到独立目录 · " + "、".join(approved["packages"]))
    installed = _worker("install", model_dir=model_dir, **args)["installed"]
    emit("隔离环境自检 · " + ("验证 CUDA 张量运算" if spec["device"] == "cuda" else "验证 CPU 与依赖"))
    check = _worker("run", installed=installed, source=_PROBE, inputs=spec, **args)
    if not check["ok"]:
        raise ValueError("Package or device self-test failed")
    proof = json.loads(check["stdout"])
    lock = linux.wheels(spec["packages"])
    expected = {p: lock[p]["version"] for p in spec["packages"]}
    if (proof["packages"] != expected or bool(proof["gpu"]) != (spec["device"] == "cuda")
            or proof["gpu"] != check.get("gpu")
            or not proof["python"].startswith("3.10.")):
        raise ValueError("Runtime mismatch")
    emit("已验证 · " + (proof["gpu"] or "CPU") + " · 依赖版本与批准内容一致")
    return dict(backend="bubblewrap", image=f"Linux · Bubblewrap · Python {proof['python']}",
                image_id=installed, limits=approved["limits"], gpu=proof["gpu"], packages=expected,
                environment=spec, device=spec["device"], resources=digest(approved),
                dataset_unit=(approved["dataset"] or {}).get("unit"))


def verify(runtime):
    spec = runtime["environment"]
    prepared = resources(spec)
    if digest(prepared) != runtime["resources"] or prepared["limits"] != runtime["limits"]:
        raise ValueError("Execution policy changed")
    return _args(spec, prepared)


def run_program(source, inputs, runtime):
    args = verify(runtime)
    if len(source.encode()) > linux.LIMITS["source_bytes"] or len(json.dumps(inputs).encode()) > linux.LIMITS["input_bytes"]:
        raise ValueError("Experimental input exceeds bounds")
    record = _worker("run", installed=runtime["image_id"], source=source, inputs=inputs, **args)
    if runtime["gpu"] and record["ok"] and (record.get("gpu") != runtime["gpu"]
                                            or type(record.get("peak_bytes")) is not int
                                            or record["peak_bytes"] <= 0):
        raise ValueError("GPU execution differs from the approved runtime")
    return record
