"""Serial, durable experiments with a sealed final evaluation.

All executed Python is trusted local code. Hashes detect accidental changes and
cooperative-worker violations; they do not defend against an actor that can edit
the state or access the host. Final inputs are omitted from agent payloads, not
protected by an operating-system sandbox.
"""

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile

from .contracts import (finite, validate_evaluation, validate_idea, validate_implementation,
                        validate_review, validate_spec, strict_loads)
from .process import ProcessCleanupError, run_process


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def _load(path):
    if path.stat().st_size > 2_097_152:
        raise ValueError(f"JSON file exceeds size limit: {path.name}")
    return strict_loads(path.read_text(encoding="utf-8"))


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _aggregate(values, rubric_ids):
    return {"correct": all(value["correct"] for value in values),
            "score": math.fsum(value["score"] / len(values) for value in values),
            "rubrics": {key: all(value["rubrics"][key] for value in values) for key in rubric_ids}}


def _atomic(path, value):
    """Replace one JSON file after flushing its bytes to disk."""
    descriptor, temporary = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(_json(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def _lock(directory):
    """An exclusive OS lock is released automatically if its owner dies."""
    with (directory / "run.lock").open("a+b") as stream:
        stream.seek(0, 2)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another process owns this campaign") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


class _Limited(Exception):
    pass


class _Stopped(Exception):
    pass


class _IntegrityError(RuntimeError):
    pass


class Campaign:
    def __init__(self, run_dir, stop_check=None, on_evaluation=None):
        self.directory = Path(run_dir).resolve()
        self.run_dir = self.directory
        self.state_path = self.directory / "state.json"
        self._stop_check = stop_check
        self._on_evaluation = on_evaluation

    @classmethod
    def create(cls, spec_path, run_dir, research_context=None):
        spec_path = Path(spec_path).resolve()
        spec = validate_spec(_load(spec_path))
        # Read everything before creating output; the task consists of three
        # standalone Python sources, with no implicit neighbouring dependencies.
        sources = {}
        for key in ("baseline", "search_evaluator", "final_evaluator"):
            source = (spec_path.parent / spec[key]).resolve()
            if not source.is_file() or source.stat().st_size > 1_048_576:
                raise ValueError(f"{key} must be a bounded Python source file")
            content = source.read_text(encoding="utf-8")
            try:
                compile(content, source.name, "exec")
            except SyntaxError as exc:
                raise ValueError(f"Invalid Python source: {key}: {exc}") from exc
            sources[key] = content
        context_text = None
        if research_context is not None:
            if not isinstance(research_context, dict):
                raise ValueError("Research context must be a JSON object")
            context_text = _json(research_context)
            if len(context_text.encode("utf-8")) > 1_048_576:
                raise ValueError("Research context exceeds size limit")
        destination = Path(run_dir).absolute()
        if destination.is_symlink() or destination.exists() and any(destination.iterdir()):
            raise ValueError("Run directory must be new or empty")
        destination.mkdir(parents=True, exist_ok=True)
        campaign = cls(destination)
        with _lock(campaign.directory):
            campaign.state = {
                "version": 1, "name": spec["name"], "question": spec["question"], "status": "ready",
                "driver": None, "used": {key: 0 for key in ("agent_calls", "search_evaluations", "final_evaluations")},
                "budget": spec["budget"], "baseline": None, "cycles": [], "best": None, "final": None,
                "sealed": False, "artifacts": {}, "pending": None, "usd_cost": None,
            }
            campaign._artifact("spec.json", _json(spec))
            for key, content in sources.items():
                campaign._artifact(f"sources/{key}.py", content)
            if context_text is not None:
                campaign._artifact("research-context.json", context_text)
            campaign._save()
        return campaign

    def status(self):
        """Read persisted state without executing or changing anything."""
        return _load(self.state_path)

    def audit(self, *, state=None):
        """Check frozen artifacts and replay summaries from their recorded results."""
        errors = []
        try:
            if state is None:
                state = self.status()
            artifacts = state["artifacts"]
            if not isinstance(artifacts, dict):
                raise ValueError("Artifact manifest must be an object")
            for relative, expected in artifacts.items():
                try:
                    if _hash(self._path(relative)) != expected:
                        errors.append(f"Artifact changed: {relative}")
                except (OSError, ValueError) as exc:
                    errors.append(f"Artifact unavailable: {relative}: {exc}")
            if not errors:
                self._audit_summaries(state)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"Invalid campaign state: {exc}")
        return {"ok": not errors, "errors": errors}

    def _audit_summaries(self, state):
        artifacts = state["artifacts"]
        if "spec.json" not in artifacts:
            raise ValueError("Frozen task spec.json is missing from the artifact manifest")
        spec = validate_spec(_load(self._path("spec.json")))
        baseline = state["baseline"]
        selected = None
        selected_cycle = None
        if baseline is not None:
            self._audit_summary(baseline["search"], spec, artifacts, "search", "baseline")
            if baseline["search"]["correct"]:
                selected, selected_cycle = baseline, 0
        for cycle in state["cycles"]:
            label = f"cycle-{cycle['id']}"
            if "search" in cycle:
                self._audit_summary(cycle["search"], spec, artifacts, "search", label)
            elif cycle["status"] in {"promoted", "not_promoted"} or cycle["promoted"]:
                raise ValueError(f"search/{label}: finished cycle is missing its summary")
            if cycle["promoted"]:
                selected, selected_cycle = cycle, cycle["id"]

        best = state["best"]
        if selected is not None:
            label = f"cycle-{selected_cycle}" if selected_cycle else "baseline"
            candidate = f"cycles/{selected_cycle}/candidate.py" if selected_cycle else "sources/baseline.py"
            if selected["candidate"] != candidate or candidate not in artifacts or selected["sha256"] != artifacts[candidate]:
                raise ValueError(f"search/{label}: selected candidate does not match the artifact manifest")
            expected = {"cycle": selected_cycle, "candidate": selected["candidate"],
                        "sha256": selected["sha256"], "score": selected["search"]["score"]}
            if not isinstance(best, dict) or not finite(best.get("score")) or best != expected:
                raise ValueError(f"search/{label}: selected search score or reference does not match audited evidence")
        elif best is not None:
            raise ValueError("search/selected: selected search record has no audited summary")

        final = state["final"]
        if state["sealed"] is not (final is not None):
            raise ValueError("final/selected: selection seal does not match final state")
        if final is not None and (best is None or final["selection"] != best or final["selected_sha256"] != best["sha256"]):
            raise ValueError("final/selected: frozen candidate does not match the audited search selection")
        for label in ("baseline", "selected"):
            summary = final[label] if final is not None else None
            if summary is not None:
                self._audit_summary(summary, spec, artifacts, "final", label)
            elif state["status"] == "complete":
                raise ValueError(f"final/{label}: complete campaign is missing its summary")

    def _audit_summary(self, summary, spec, artifacts, phase, label):
        location = f"{phase}/{label}"
        if not isinstance(summary, dict):
            raise ValueError(f"{location}: missing or invalid evaluation summary")
        seeds = spec[f"{phase}_seeds"]
        records = summary.get("evaluations")
        if not isinstance(records, list) or len(records) != len(seeds):
            raise ValueError(f"{location}: expected one evaluation record per contracted seed")
        values = []
        for seed, record in zip(seeds, records, strict=True):
            path = f"evaluations/{location}/{seed}/result.json"
            if not isinstance(record, dict) or type(record.get("seed")) is not int or record["seed"] != seed:
                raise ValueError(f"{location}: evaluation record does not match contracted seed {seed}")
            if record.get("result") != path:
                raise ValueError(f"{location}: unexpected result path for seed {seed}")
            if path not in artifacts or record.get("result_sha256") != artifacts[path]:
                raise ValueError(f"{location}: result digest does not match the manifest for seed {seed}")
            if f"evaluations/{location}/{seed}/error.txt" in artifacts:
                raise ValueError(f"{location}: seed {seed} is recorded as failed")
            try:
                values.append(validate_evaluation(_load(self._path(path)), spec["rubrics"]))
            except (OSError, ValueError) as exc:
                raise ValueError(f"{location}: invalid result for seed {seed}: {exc}") from exc
        expected = _aggregate(values, spec["rubrics"])
        if not finite(summary.get("score")) or summary["score"] != expected["score"]:
            raise ValueError(f"{location}: score does not match retained results")
        if summary.get("correct") is not expected["correct"]:
            raise ValueError(f"{location}: correctness does not match retained results")
        rubrics = summary.get("rubrics")
        if (not isinstance(rubrics, dict) or rubrics.keys() != expected["rubrics"].keys()
                or any(rubrics[key] is not value for key, value in expected["rubrics"].items())):
            raise ValueError(f"{location}: rubrics do not match retained results")

    def _path(self, relative):
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Artifact path escaped the campaign")
        target = self.directory / path
        if any(part.is_symlink() for part in (target, *target.parents)):
            raise ValueError("Campaign artifact paths must not contain symlinks")
        if self.directory not in target.resolve().parents:
            raise ValueError("Artifact path escaped the campaign")
        return target

    def _save(self):
        _atomic(self.state_path, self.state)

    def _artifact(self, relative, text):
        path = self._path(relative)
        if path.exists():
            raise _IntegrityError(f"Artifact already exists: {relative}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        self.state["artifacts"][relative] = _hash(path)
        return relative

    def _verify(self):
        for relative, expected in self.state["artifacts"].items():
            try:
                if _hash(self._path(relative)) != expected:
                    raise _IntegrityError(f"Artifact changed: {relative}")
            except (OSError, ValueError) as exc:
                raise _IntegrityError(f"Artifact unavailable: {relative}: {exc}") from exc

    def _start(self):
        self.state = self.status()
        if self.state["pending"] is not None or self.state["status"] in {"searching", "finalizing"}:
            pending = self.state["pending"] or {"phase": self.state["status"]}
            self.state.update(status="interrupted", error="Uncertain work was interrupted; automatic replay is forbidden",
                              interruption=pending, pending=None)
            if pending.get("cycle"):
                self.state["cycles"][pending["cycle"] - 1]["status"] = "interrupted"
            for cycle in self.state["cycles"]:
                if cycle["status"] == "running":
                    cycle["status"] = "interrupted"
            self._save()
        self._verify()
        self.spec = validate_spec(_load(self.directory / "spec.json"))

    def _reserve(self, resource, phase, cycle=None):
        self._verify()
        if self._stop_check is not None:
            self._stop_check()
        if (self.directory / "STOP").exists():
            raise _Stopped("STOP file prevents further execution")
        if self.state["used"][resource] >= self.spec["budget"][resource]:
            raise _Limited(f"{resource} budget exhausted")
        self.state["used"][resource] += 1
        self.state["pending"] = {"phase": phase, "resource": resource, "cycle": cycle}
        self._save()

    def _settle(self):
        self.state["pending"] = None
        self._save()

    def _payload(self, cycle):
        public_task = {key: self.spec[key] for key in
                       ("name", "question", "rubrics", "direction", "search_seeds")}
        public_task["search_evaluator"] = self._path("sources/search_evaluator.py").read_text(encoding="utf-8")
        history = [{"id": item["id"], "status": item["status"], "idea": item.get("idea"),
                    "score": item.get("search", {}).get("score"), "promoted": item.get("promoted", False),
                    "review": item.get("review"), "error": item.get("error")}
                   for item in self.state["cycles"] if item["id"] < cycle]
        payload = {"task": public_task, "cycle": cycle, "history": history,
                   "best_source": self._path(self.state["best"]["candidate"]).read_text(encoding="utf-8")}
        if "research-context.json" in self.state["artifacts"]:
            payload["research_context"] = _load(self._path("research-context.json"))
        return payload

    def _agent(self, driver, role, payload, cycle):
        self._reserve("agent_calls", role, cycle)
        relative = f"cycles/{cycle}/{role}"
        self._artifact(relative + "-request.json", _json(payload))
        self._save()
        try:
            result = driver.respond(role, json.loads(_json(payload)))
            self._verify()
            self._artifact(relative + "-response.json", _json(result))
            self._settle()
            return result
        except Exception as exc:
            self._artifact(relative + "-error.txt", str(exc))
            self._settle()
            if isinstance(exc, ProcessCleanupError):
                raise _IntegrityError("Agent process cleanup is uncertain; dispatch blocked") from exc
            raise

    def _execution_policy(self):
        if "research-context.json" not in self.state["artifacts"]:
            return {}
        policy = _load(self._path("research-context.json")).get("execution_policy", {})
        if not isinstance(policy, dict) or type(policy.get("patience", 0)) is not int or policy.get("patience", 0) < 0:
            raise ValueError("Invalid campaign execution policy")
        return policy

    def _evaluator_env(self):
        # Keep credentials out of generated evaluator processes. This is not a sandbox.
        if not self._execution_policy().get("clean_environment"):
            return None
        allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMPDIR", "TMP", "LANG", "LC_ALL"}
        return {k: v for k, v in os.environ.items() if k.upper() in allowed} | {"PYTHONUTF8": "1"}

    def _evaluate(self, candidate, phase, label, cycle=None):
        evaluator = f"sources/{phase}_evaluator.py"
        results = []
        values = []
        for seed in self.spec[f"{phase}_seeds"]:
            self._reserve(f"{phase}_evaluations", f"{phase}:{label}:{seed}", cycle)
            relative = f"evaluations/{phase}/{label}/{seed}"
            folder = self._path(relative)
            folder.mkdir(parents=True, exist_ok=False)
            output = folder / "result.json"
            try:
                process = run_process([sys.executable, "-B", str(self._path(evaluator)), "--candidate",
                                       str(self._path(candidate)), "--seed", str(seed), "--output", str(output)],
                                      folder, self.spec["timeout_seconds"], env=self._evaluator_env())
                for name in ("stdout", "stderr"):
                    self._artifact(f"{relative}/{name}.log", process[name])
                self._verify()
                result_path = f"{relative}/result.json"
                # Freeze emitted bytes before validating, preserving malformed evidence.
                if output.exists():
                    self.state["artifacts"][result_path] = _hash(self._path(result_path))
                self._save()
                if process["returncode"] != 0:
                    raise RuntimeError(f"Evaluator exited with code {process['returncode']}")
                result = validate_evaluation(_load(output), self.spec["rubrics"])
                values.append(result)
                record = {"seed": seed, "result": result_path, "result_sha256": self.state["artifacts"][result_path]}
                for name in ("stdout", "stderr"):
                    path = f"{relative}/{name}.log"
                    record[name] = path
                    record[f"{name}_sha256"] = self.state["artifacts"][path]
                results.append(record)
                self._settle()
            except Exception as exc:
                for name in ("stdout", "stderr"):
                    log = f"{relative}/{name}.log"
                    if hasattr(exc, name) and not self._path(log).exists():
                        self._artifact(log, getattr(exc, name))
                self._artifact(f"{relative}/error.txt", str(exc))
                self._settle()
                if isinstance(exc, ProcessCleanupError):
                    raise _IntegrityError("Evaluator cleanup is uncertain; dispatch blocked") from exc
                raise
        summary = _aggregate(values, self.spec["rubrics"])
        if self._on_evaluation:
            self._on_evaluation(phase, label, cycle, len(results), summary["score"] if phase == "search" else None)
        return {**summary, "evaluations": results}

    def _enough(self, **counts):
        for key, count in counts.items():
            if self.state["used"][key] + count > self.spec["budget"][key]:
                raise _Limited(f"Insufficient {key} budget for the complete phase")

    def run(self, driver, cycles=None):
        if cycles is not None and (type(cycles) is not int or cycles < 0):
            raise ValueError("cycles must be a nonnegative integer or None")
        with _lock(self.directory):
            try:
                self._start()
                if self.state["sealed"]:
                    raise ValueError("Search is sealed; no further agent calls are permitted")
                if self.state["status"] in {"blocked", "interrupted"}:
                    return self.state
                if not isinstance(driver.name, str) or not driver.name:
                    raise ValueError("Driver requires a nonempty name")
                if self.state["driver"] not in (None, driver.name):
                    raise ValueError("A campaign cannot silently change drivers")
                self.state.update(driver=driver.name, status="searching")
                self.state.pop("error", None)
                self._save()
                if self.state["baseline"] is None:
                    self._enough(search_evaluations=len(self.spec["search_seeds"]))
                    summary = self._evaluate("sources/baseline.py", "search", "baseline")
                    baseline = {"candidate": "sources/baseline.py", "sha256": self.state["artifacts"]["sources/baseline.py"],
                                "search": summary}
                    self.state["baseline"] = baseline
                    if not summary["correct"]:
                        raise _IntegrityError("Baseline failed correctness; search is blocked")
                    self.state["best"] = {"candidate": baseline["candidate"], "sha256": baseline["sha256"],
                                          "score": summary["score"], "cycle": 0}
                    self._save()
                remaining = self.spec["budget"]["cycles"] - len(self.state["cycles"])
                count = remaining if cycles is None else min(remaining, cycles)
                patience = self._execution_policy().get("patience", 0)
                for _ in range(count):
                    if patience and len(self.state["cycles"]) - self.state["best"]["cycle"] >= patience:
                        self.state["stop_reason"] = f"No promotion in the last {patience} cycles"
                        break
                    self._enough(agent_calls=3, search_evaluations=len(self.spec["search_seeds"]))
                    if (self.directory / "STOP").exists():
                        raise _Stopped("STOP file prevents further execution")
                    cycle = {"id": len(self.state["cycles"]) + 1, "status": "running",
                             "promoted": False, "contract_complete": False}
                    self.state["cycles"].append(cycle)
                    self._save()  # A cycle consumes its budget even if ideation fails.
                    try:
                        payload = self._payload(cycle["id"])
                        idea = validate_idea(self._agent(driver, "ideate", payload, cycle["id"]), self.spec["rubrics"])
                        cycle["idea"] = idea
                        implementation = validate_implementation(self._agent(driver, "implement", {**payload, "idea": idea}, cycle["id"]))
                        path = self._artifact(f"cycles/{cycle['id']}/candidate.py", implementation["source"])
                        cycle.update(candidate=path, sha256=self.state["artifacts"][path])
                        self._save()
                        evaluation = self._evaluate(path, "search", f"cycle-{cycle['id']}", cycle["id"])
                        cycle["search"] = evaluation
                        self._save()
                        review = validate_review(self._agent(driver, "review", {**payload, "idea": idea,
                                                 "candidate_source": implementation["source"], "evaluation": evaluation}, cycle["id"]))
                        cycle["review"] = review
                        self._verify()
                        if (self.directory / "STOP").exists():
                            raise _Stopped("STOP file prevents promotion")
                        cycle["contract_complete"] = evaluation["correct"] and review["accepted"] and all(
                            evaluation["rubrics"][key] for key in idea["rubric_ids"])
                        improvement = evaluation["score"] - self.state["best"]["score"]
                        if self.spec["direction"] == "minimize":
                            improvement = -improvement
                        cycle["promoted"] = evaluation["correct"] and review["accepted"] and improvement > 0
                        cycle["status"] = "promoted" if cycle["promoted"] else "not_promoted"
                        if cycle["promoted"]:
                            self.state["best"] = {"candidate": path, "sha256": cycle["sha256"],
                                                  "score": evaluation["score"], "cycle": cycle["id"]}
                        self._save()
                    except (_IntegrityError, _Limited, _Stopped):
                        cycle["status"] = "interrupted"
                        raise
                    except Exception as exc:
                        cycle.update(status="failed", error=str(exc))
                        self._save()
                finished = self.state.get("stop_reason") or len(self.state["cycles"]) >= self.spec["budget"]["cycles"]
                self.state["status"] = "search_complete" if finished else "paused"
                self._save()
            except (_Limited, _Stopped, _IntegrityError) as exc:
                self.state.update(status="limited" if isinstance(exc, _Limited) else "stopped" if isinstance(exc, _Stopped) else "blocked", error=str(exc))
                self._save()
            except Exception as exc:
                # Explicit API misuse (including search after sealing) remains visible.
                if not hasattr(self, "state") or self.state.get("sealed"):
                    raise
                self.state.update(status="blocked", error=str(exc))
                self._save()
            return self.state

    def finalize(self):
        with _lock(self.directory):
            try:
                self._start()
                if self.state["sealed"]:
                    return self.state
                if self.state["status"] in {"blocked", "interrupted"} or self.state["best"] is None:
                    raise ValueError("A valid baseline and settled search are required before finalization")
                self._verify()
                selected = dict(self.state["best"])
                self.state.update(sealed=True, status="finalizing",
                                  final={"selected_sha256": selected["sha256"], "selection": selected,
                                         "baseline": None, "selected": None})
                self._save()  # Selection seals durably before any held-out access.
                self._enough(final_evaluations=2 * len(self.spec["final_seeds"]))
                self.state["final"]["baseline"] = self._evaluate("sources/baseline.py", "final", "baseline")
                self._save()
                self.state["final"]["selected"] = self._evaluate(selected["candidate"], "final", "selected")
                self._verify()
                self.state.update(status="complete")
                self.state.pop("error", None)
                self._save()
            except Exception as exc:
                if not hasattr(self, "state"):
                    raise
                self.state.update(status="final_failed" if self.state["sealed"] else "blocked", error=str(exc))
                self._save()
            return self.state
