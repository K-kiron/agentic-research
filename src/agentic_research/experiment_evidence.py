"""Read a completed paired experiment without reopening the workflow or its runtime."""

from hashlib import sha256

from .contracts import strict_loads
from .core import _load
from .experiment_contract import score
from .isolated_lab import MAX_REPAIRS, MAX_ROUNDS, _name, _program, _protocol
from .workspace_lab import adapter, digest


def _require(condition):
    if not condition:
        raise ValueError("Inconsistent experiment evidence")


def _match(actual, expected):
    # Compare typed JSON. In particular a boolean must not stand in for an integer.
    _require(digest(actual) == digest(expected))


def _inputs(split, lab):
    plan = lab["plan"]
    sides = ("dev", "final")
    data = {k: dict(seeds=split[k], parameters=plan["parameters"]) for k in sides}
    _require(set(split["dev"]).isdisjoint(split["final"]))
    if lab.get("environment", {}).get("dataset"):
        records = split["records"]
        for k in sides:
            _require(isinstance(records[k], list) and len(records[k]) == plan["samples"])
            data[k]["records"] = records[k]
        _require(len(set(records["dev"] + records["final"])) == 2 * plan["samples"])
    else:
        _require("records" not in split)
    return data


def _check_environment(read, lab, history):
    if lab["kind"] == "isolated":
        return
    from .configured_lab import _binding
    approval = next(r for r in reversed(history) if r["action"] == "provision")
    stored = read(f"environment-{lab['version']}")
    _match(stored["approval"], approval)
    _match(stored["binding"], _binding(lab))
    _match(stored["runtime"], lab["runtime"])
    _require(approval["resources"] == digest(stored["binding"]))
    if lab["kind"] == "hub":
        from .hub_lab import _registry
        registry = read(f"registry-{lab['version']}")
        _match(registry, _registry(lab))
        _require(approval["registry"] == digest(registry))


def _decisions(read, state):
    lab, history = state["lab"], state["history"]
    _require(type(lab["iteration"]) is int and 1 <= lab["iteration"] <= MAX_ROUNDS)
    decisions = [r for r in history if r["action"] in ("select", "pilot", "seal", "finish")]
    expected = ["select"] + ["pilot"] * lab["iteration"] + ["seal", "finish"]
    _require([r["action"] for r in decisions] == expected)
    select, *pilots, seal, finish = decisions
    _match(read("selection")["decision"], select)
    _require(select["question"] == lab["question"] and select["selected"] == state["selected"]
             and select["experiment"] == lab["kind"])
    _match(read("archive"), finish)
    _require(history[-1] == finish)
    _check_environment(read, lab, history[history.index(select):history.index(pilots[0])])
    return pilots, seal


def _verify(read, state):
    lab = state["lab"]
    _require(state["status"] == "complete" and state["work"] == "done" and lab["phase"] == "done")
    _require(lab["kind"] in ("hub", "configured", "isolated"))
    version = lab["version"]
    _require(type(version) is int)
    pilots, seal = _decisions(read, state)
    protocol = read(f"protocol-{version}")
    _match(protocol, _protocol(lab))
    split = read(f"split-{version}")
    _require(digest(split) == protocol["split"])
    inputs = _inputs(split, lab)

    def verify_run(name, run, approval, side):
        i, repair = run["iteration"], run["repair"]
        _require(type(i) is int and type(repair) is int and i == approval["iteration"])
        _require(approval["protocol"] == digest(protocol))
        program = read(f"program-{version}-{i}-{repair}")
        _match(program, dict(protocol=protocol, iteration=i, repair=repair, code=run["code"]))
        _require(run["digest"] == digest(program))
        _match(run["inputs"], inputs[side])
        _match(read(name + "-started"), dict(program=program, inputs=inputs[side], approval=approval))
        if run["ok"]:
            summary = score(run["stdout"], lab["plan"], inputs[side]["seeds"], final=side == "final")
            _match(run["summary"], summary)

    previous = None
    for attempt in lab["attempts"]:
        i, repair = attempt["iteration"], attempt["repair"]
        _require(1 <= i <= len(pilots))
        pilot = pilots[i - 1]
        _require(0 <= repair <= pilot["max_repairs"] <= MAX_REPAIRS)
        if repair == 0:
            _require(i == (previous["iteration"] + 1 if previous else 1))
            _require(pilot["digest"] == attempt["digest"])
        else:
            _require(previous and not previous["ok"] and previous["iteration"] == i
                     and previous["repair"] + 1 == repair)
        name = _name(i, repair)
        dev = read(name)
        verify_run(name, dev, pilot, "dev")
        if dev["ok"]:
            dev["review"] = read(f"review-{i}-response")
        _match(attempt, dev)
        previous = dev

    held = read("final")
    _match(held, lab["final_run"])
    _require(previous and previous["ok"] is True and held["ok"] is True)
    _require(seal["iteration"] == lab["iteration"] and seal["digest"] == digest(_program(lab)))
    _require(previous["digest"] == seal["digest"] == lab["digest"] == held["digest"])
    verify_run("final", held, seal, "final")
    _match(lab["result"], held["summary"])
    _require(state["verdict"] == lab["result"]["verdict"] and state["answer"] == lab["analysis"]["finding"])
    evidence = adapter(lab).files({k: v for k, v in lab.items() if k != "analysis"})
    _match(read("report"), dict(summary=held["summary"], analysis=lab["analysis"], protocol=protocol,
                                digest=held["digest"], evidence=list(evidence)))
    return held


def verified_final(study, state):
    """Verify an archived Study against its workspace snapshot, returning only the retained run."""
    try:
        manifest = _load(study.state_path)
        _require(manifest["status"] == "lab_complete" and study.audit()["ok"])

        def read(name):
            path = f"review/lab/{name}.json"
            expected = manifest["artifacts"][path]
            raw = study._path(path).read_bytes()
            _require(len(raw) <= 2_097_152 and sha256(raw).hexdigest() == expected)
            return strict_loads(raw.decode("utf-8"))

        return _verify(read, state)
    except (OSError, KeyError, IndexError, AttributeError, TypeError, ValueError, ArithmeticError,
            RecursionError, StopIteration):
        # Never pass untrusted record text, local paths or parser diagnostics back to the browser.
        raise ValueError("Incomplete or changed experiment evidence") from None
