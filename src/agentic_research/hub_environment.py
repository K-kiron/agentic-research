"""Freeze public metadata before approval, then materialize a private, offline Hub runtime."""

from hashlib import sha256
import json
import math
from pathlib import Path

from . import experiment_environment as local
from . import hub_resources as hub
from . import linux_environment as linux
from .contracts import shape
from .workspace_lab import digest


def _policy():
    names = ("hub_environment.py", "hub_resources.py", "wheel_resolver.py", "wheel_install.py",
             "experiment_data.py", "experiment_contract.py", "experiment_statistics.py")
    return digest([local._policy(), *[sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in names]])


def _find(candidates, name):
    for entry in candidates:
        if entry["id"] == name:
            return entry
    raise ValueError("Choose an existing search result")


def select(answer, candidates):
    from . import wheel_resolver as resolver
    shape(answer, ("model", "dataset", "filename", "device", "packages", "rationale"), "Hub choice")
    _find(candidates["models"], answer["model"])
    dataset = _find(candidates["datasets"], answer["dataset"])
    if not any(item["name"] == answer["filename"] for item in dataset["files"]):
        raise ValueError("Choose a listed dataset file")
    if answer["device"] not in ("cpu", "cuda"):
        raise ValueError("Choose CPU or CUDA")
    names = resolver.names(answer["packages"])
    if not {"torch", "transformers"} <= set(names):
        raise ValueError("Hub model experiments require torch and transformers")
    why = answer["rationale"]
    if not isinstance(why, str) or not why.strip() or len(why) > 1800:
        raise ValueError("Explain the choice of model, dataset, device and packages")
    return dict(answer, packages=sorted(answer["packages"]))


def _licenses(wheels):
    all_labels = json.loads(Path(__file__).with_name("wheel_licenses.json").read_text("utf8"))
    labels = {}
    for name, item in wheels.items():
        if "metadata_sha256" in item:
            continue
        label = all_labels.get(name)
        if not label or label["wheel"] != item["sha256"] or not label["license"]:
            raise ValueError("Missing license evidence for a bundled file")
        labels[name] = label
    return labels


def _resources(spec, dataset, model, wheels):
    from . import wheel_resolver as resolver
    resolver.validate(spec["packages"], wheels)
    if (hub.validate(model)["kind"] != "models" or model["repo"] != spec["model"]
            or hub.validate(dataset)["kind"] != "datasets" or dataset["repo"] != spec["dataset"]
            or dataset["filename"] != spec["filename"]):
        raise ValueError("Resource identity mismatch")
    files = [*dataset["files"], *model["files"], *wheels.values(), linux._BWRAP]
    packages = [name + "==" + wheels[name]["version"] for name in resolver.names(spec["packages"])]
    return dict(dataset=dataset, model=model, packages=packages, wheels=wheels,
                download_mb=math.ceil(sum(f["bytes"] for f in files) / 1e6),
                bundled_licenses=_licenses(wheels), limits=linux.LIMITS.copy(), lock=digest(wheels), policy=_policy())


def resolve(spec, candidates, emit):
    from . import wheel_resolver as resolver
    selected = select(spec, candidates)
    model = _find(candidates["models"], selected["model"])
    dataset = _find(candidates["datasets"], selected["dataset"])
    emit("核对选定版本、许可证声明和文件指纹")
    m = hub.resolve("models", model["id"], model["revision"])
    d = hub.resolve("datasets", dataset["id"], dataset["revision"], selected["filename"])
    for entry, lock in ((model, m), (dataset, d)):
        if any(entry[k] != lock[k] for k in ("license", "revision", "source")):
            raise ValueError("Hub metadata changed during selection")
    emit("解析依赖与许可证 · " + "、".join(selected["packages"]))
    return _resources(selected, d, m, resolver.resolve(selected["packages"]))


def validate(spec, approved):
    if _resources(spec, approved["dataset"], approved["model"], approved["wheels"]) != approved:
        raise ValueError("Hub resources changed")


_PROBE = """import importlib.metadata as meta, json, sys
import torch, transformers
from transformers import AutoConfig, PreTrainedTokenizerFast
request = json.load(sys.stdin)
gpu = None
if request['device'] == 'cuda':
    assert torch.cuda.is_available()
    assert torch.tensor([2., 3.], device='cuda').square().sum().item() == 13
    gpu = torch.cuda.get_device_name(0)
config = AutoConfig.from_pretrained('/model', local_files_only=True, trust_remote_code=False)
assert not getattr(config, 'auto_map', None)
assert config.architectures == [request['architecture']]
assert hasattr(transformers, request['architecture'])
tokenizer = PreTrainedTokenizerFast(tokenizer_file='/model/tokenizer.json')
assert len(tokenizer) > 0
print(json.dumps(dict(gpu=gpu, python=sys.version.split()[0],
    packages={name:meta.version(name) for name in request['packages']})))
"""


def provision(directory, spec, approved, emit):
    validate(spec, approved)
    for key in ("dataset", "model"):
        item = approved[key]
        emit("按固定版本核验并获取 " + item["title"])
        hub.acquire(item, directory / key, emit)
    model_files = hub.verified_files(approved["model"], directory / "model")
    dataset_files = hub.verified_files(approved["dataset"], directory / "dataset")
    args = dict(packages=[], model_files=model_files, device=spec["device"], hub=True)
    wheels = approved["wheels"]
    extra = {k: v for k, v in wheels.items() if k not in approved["bundled_licenses"]}
    emit(f"核验并安装 {len(wheels)} 个锁定依赖 · 其中 {len(extra)} 个来自本次解析")
    installed = local._worker("install", model_dir=local._linux_path(directory / "model"),
                              bundled=sorted(approved["bundled_licenses"]), extra=extra,
                              lock=approved["lock"], **args)["installed"]
    emit("隔离自检 · 依赖版本、设备运算、模型架构和分词器")
    request = dict(device=spec["device"], packages=sorted(wheels), architecture=approved["model"]["architecture"])
    check = local._worker("run", installed=installed, inputs=request, source=_PROBE, **args)
    if not check["ok"]:
        raise ValueError("Package or model self-test failed")
    proof = json.loads(check["stdout"])
    versions = {name: entry["version"] for name, entry in wheels.items()}
    if (not isinstance(proof, dict) or proof.get("packages") != versions or proof.get("python") != "3.10.12"
            or proof.get("gpu") != check.get("gpu") or bool(proof.get("gpu")) != (spec["device"] == "cuda")):
        raise ValueError("Runtime mismatch")
    emit("已验证 · " + (proof.get("gpu") or "CPU") + " · " + request["architecture"])
    return dict(backend="bubblewrap", image="Linux · Bubblewrap · Python 3.10.12", image_id=installed,
                device=spec["device"], gpu=proof.get("gpu"), resources=digest(approved),
                packages=versions, limits=approved["limits"], policy=approved["policy"], environment=spec,
                architecture=request["architecture"], model_files=model_files, dataset_files=dataset_files,
                dataset_unit=approved["dataset"]["unit"])


def verify(runtime):
    if runtime["policy"] != _policy() or runtime["limits"] != linux.LIMITS:
        raise ValueError("Execution policy changed")


def run_program(source, inputs, runtime):
    verify(runtime)
    record = local._worker("run", hub=True, packages=[], model_files=runtime["model_files"], device=runtime["device"],
                           installed=runtime["image_id"], inputs=inputs, source=source)
    if runtime["gpu"] and record["ok"] and (record.get("gpu") != runtime["gpu"]
                                            or type(record.get("peak_bytes")) is not int
                                            or record["peak_bytes"] <= 0):
        raise ValueError("Unconfirmed GPU measurement")
    return record
