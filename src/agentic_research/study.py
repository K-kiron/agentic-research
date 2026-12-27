"""Source-grounded research planning around the local experiment engine.

The workflow validates structure, references and retained bytes. Agent interpretations,
literature coverage, evaluator quality and scientific conclusions still require review.
"""

from copy import deepcopy
import os
from pathlib import Path

from .core import Campaign, _atomic, _hash, _json, _load, _lock, _IntegrityError, _Limited, _Stopped
from .research_contracts import STAGES, STAGE_INSTRUCTIONS, validate_brief, validate_stage


_TERMINAL = {"rejected", "revision_required", "blocked", "interrupted", "complete", "lab_active", "lab_complete"}
_IN_FLIGHT = {"planning", "executing", "synthesizing"}


class Study:
    def __init__(self, study_dir, *, on_evaluation=None, checkpoint=None):
        self.directory = Path(study_dir).resolve()
        self.state_path = self.directory / "state.json"
        self.on_evaluation = on_evaluation
        self.checkpoint = checkpoint

    @classmethod
    def create(cls, brief_path, study_dir):
        brief_path = Path(brief_path).resolve()
        brief = deepcopy(validate_brief(_load(brief_path)))
        snapshots = {}
        total = 0
        for source in brief["sources"]:
            path = (brief_path.parent / source["path"]).resolve()
            if not path.is_file() or path.stat().st_size > 1_048_576:
                raise ValueError("Each source must be a bounded UTF-8 text file")
            content = path.read_bytes().decode("utf-8")
            total += len(content.encode("utf-8"))
            if not content.strip() or total > 2_097_152:
                raise ValueError("Source corpus must contain nonempty text and fit within 2 MiB")
            source["path"] = f"sources/{source['id']}.txt"
            snapshots[source["path"]] = content
        destination = Path(study_dir).absolute()
        if destination.is_symlink() or destination.exists() and any(destination.iterdir()):
            raise ValueError("Study directory must be new or empty")
        destination.mkdir(parents=True, exist_ok=True)
        study = cls(destination)
        with _lock(study.directory):
            study.state = {
                "version": 1, "kind": "study", "name": brief["name"], "topic": brief["topic"],
                "status": "ready", "driver": None, "budget": brief["budget"],
                "used": {"agent_calls": 0}, "pending": None, "documents": {},
                "artifacts": {}, "execution": None,
            }
            study._artifact("brief.json", _json(brief))
            for path, content in snapshots.items():
                study._artifact(path, content)
            study._save()
        return study

    def status(self):
        state = _load(self.state_path)
        # Persist references, not duplicated long documents. Each accepted response
        # has its own bounded, immutable file, while callers receive a full view.
        state["documents"] = {role: _load(self._path(path)) for role, path in state["documents"].items()}
        if state["execution"] is not None:
            state["execution"]["experiments"] = [
                _load(self._path(path)) for path in state["execution"]["experiments"]]
        return state

    def _path(self, relative):
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Artifact path escaped the study")
        target = self.directory / path
        if any(part.is_symlink() for part in (target, *target.parents)):
            raise ValueError("Study artifact paths must not contain symlinks")
        if self.directory not in target.resolve().parents:
            raise ValueError("Artifact path escaped the study")
        return target

    def _save(self):
        persisted = {**self.state, "documents": {
            role: f"phases/{role}/response.json" for role in self.state["documents"]}}
        if self.state["execution"] is not None:
            persisted["execution"] = {"experiments": [
                record if isinstance(record, str) else f"experiments/{record['id']}/record.json"
                for record in self.state["execution"]["experiments"]]}
        _atomic(self.state_path, persisted)

    def _artifact(self, relative, content):
        path = self._path(relative)
        if path.exists():
            raise _IntegrityError(f"Artifact already exists: {relative}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        self.state["artifacts"][relative] = _hash(path)

    def audit(self):
        errors = []
        try:
            for path, expected in _load(self.state_path)["artifacts"].items():
                try:
                    if _hash(self._path(path)) != expected:
                        errors.append(f"Artifact changed: {path}")
                except (OSError, ValueError) as exc:
                    errors.append(f"Artifact unavailable: {path}: {exc}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"Invalid study state: {exc}")
        return {"ok": not errors, "errors": errors}

    def _verify(self):
        for path, expected in self.state["artifacts"].items():
            try:
                if _hash(self._path(path)) != expected:
                    raise _IntegrityError(f"Artifact changed: {path}")
            except (OSError, ValueError) as exc:
                raise _IntegrityError(f"Artifact unavailable: {path}: {exc}") from exc

    def _start(self):
        # Check frozen bytes before parsing referenced documents, so damaged JSON
        # is reported as changed evidence without losing accepted references.
        self.state = _load(self.state_path)
        if self.state["pending"] is not None or self.state["status"] in _IN_FLIGHT:
            self.state.update(status="interrupted", interruption=self.state["pending"], pending=None,
                              error="Uncertain work was interrupted; automatic replay is forbidden")
            self._save()
        self._verify()
        self.state = self.status()
        self.brief = self.read_brief(self.state)

    def read_brief(self, state):
        """The original topic stays immutable when a reviewed corpus is added."""
        path = "review/discovery/brief.json"
        return validate_brief(_load(self._path(path if path in state["artifacts"] else "brief.json")))

    def _bind(self, driver):
        if not isinstance(driver.name, str) or not driver.name:
            raise ValueError("Driver requires a nonempty name")
        if self.state["driver"] not in (None, driver.name):
            raise ValueError("A study cannot silently change drivers")
        self.state["driver"] = driver.name

    def _stop(self):
        if self.checkpoint:
            self.checkpoint()
        if (self.directory / "STOP").exists():
            raise _Stopped("STOP file prevents further execution")

    def _sources(self):
        return {item["id"]: {**{k: v for k, v in item.items() if k not in {"id", "path"}},
                              "text": self._path(item["path"]).read_bytes().decode("utf-8")}
                for item in self.brief["sources"]}

    def _payload(self, role):
        documents = deepcopy(self.state["documents"])
        # Final programs and seeds are never provided for further candidate search.
        for experiment in documents.get("design", {}).get("experiments", []):
            experiment["task"].pop("final_evaluator", None)
            experiment["task"].pop("final_seeds", None)
            experiment["sources"].pop("final_evaluator", None)
        payload = {"topic": self.brief["topic"], "as_of": self.brief["as_of"], "sources": self._sources(),
                   "documents": documents, "instructions": STAGE_INSTRUCTIONS[role]}
        if "agenda/decision.json" in self.state["artifacts"]:
            cards = _load(self._path("agenda/cards.json"))
            selected = _load(self._path("agenda/decision.json"))["selected"]
            payload["selected_card"] = next(c for c in cards if c["id"] == selected)
            config = _load(self._path("agenda/config.json"))
            payload["constraints"] = config["limits"]
            if role == "design" and "design_note" in config:
                payload["design_note"] = config["design_note"]
                payload["instructions"] += (
                    " Apply the operator's design_note when implementing the planned comparison. "
                    "Preserve all budget, evidence, interface and safety requirements."
                )
        if role == "synthesis":
            payload["evidence"] = self.state["execution"]
            if "constraints" in payload:
                payload["search_summary"] = {}
                for entry in self.state["execution"]["experiments"]:
                    run = _load(self._path(entry["state"]["path"]))
                    chosen = (run.get("final") or {}).get("selection") or {}
                    baseline = run.get("baseline") or {}
                    distinct = bool(chosen and chosen["sha256"] != baseline.get("sha256"))
                    payload["search_summary"][entry["id"]] = {
                        "distinct_candidate": distinct, "selected_cycle": chosen.get("cycle"),
                        "stop_reason": run.get("stop_reason"),
                        "cycles": [{"id": c["id"], "status": c["status"],
                                    "hypothesis": c.get("idea", {}).get("hypothesis"),
                                    "review": c.get("review", {}).get("rationale")} for c in run["cycles"]],
                    }
                payload["instructions"] += (
                    " Search history is exploratory. If any distinct_candidate is false or any test is invalid,"
                    " return inconclusive with unresolved contributions. Never use a self-comparison as evidence."
                )
        return payload

    def _call(self, driver, role):
        self._verify()
        self._stop()
        if self.state["used"]["agent_calls"] >= self.state["budget"]["agent_calls"]:
            raise _Limited("Research agent-call budget exhausted")
        self.state["used"]["agent_calls"] += 1
        self.state["pending"] = {"phase": role, "resource": "agent_calls"}
        self._save()
        relative = f"phases/{role}"
        try:
            payload = self._payload(role)
            self._artifact(f"{relative}/request.json", _json(payload))
            self._save()
            response = driver.respond(role, deepcopy(payload))
            self._verify()
            encoded = _json(response)
            if len(encoded.encode("utf-8")) > 2_097_152:
                raise ValueError("Research response exceeds 2 MiB")
            self._artifact(f"{relative}/response.json", encoded)
            self._save()
            result = validate_stage(role, response, self.state["documents"], self._sources(),
                                    self.state["execution"])
            if role == "design" and "constraints" in payload:
                from .pipeline import check_workload
                check_workload(result, payload["constraints"])
            if role == "synthesis" and any(not v["distinct_candidate"]
                                           for v in payload.get("search_summary", {}).values()):
                if (any(a["verdict"] != "inconclusive" for a in result["answers"]) or
                        any(c["status"] != "unresolved" for c in result["contributions"])):
                    raise ValueError("A baseline self-comparison cannot support a decisive research finding")
            self.state["documents"][role] = deepcopy(result)
            self.state["pending"] = None
            self._save()
            return result
        except Exception as exc:
            self._artifact(f"{relative}/error.txt", str(exc))
            # A dispatched phase is never silently repeated, including invalid output.
            self.state.update(pending=None, status="blocked", error=str(exc))
            self._save()
            raise

    def _failure(self, error):
        if not hasattr(self, "state"):
            raise error
        if self.state.get("status") != "blocked":
            self.state["status"] = ("limited" if isinstance(error, _Limited)
                                    else "stopped" if isinstance(error, _Stopped) else "blocked")
        self.state["error"] = str(error)
        self._save()
        return self.state

    def plan(self, driver, stages=None):
        if stages is not None and (type(stages) is not int or stages <= 0):
            raise ValueError("stages must be a positive integer")
        with _lock(self.directory):
            try:
                self._start()
                if self.state["status"] in _TERMINAL or "design" in self.state["documents"]:
                    return self.state
                self._bind(driver)
                remaining = [role for role in STAGES if role != "synthesis" and role not in self.state["documents"]]
                for role in remaining[:stages]:
                    self.state["status"] = "planning"
                    self._save()
                    result = self._call(driver, role)
                    if role == "questions" and not result["selected_rq_ids"]:
                        self.state["status"] = "rejected"
                    elif role == "literature" and result["coverage"] == "insufficient":
                        self.state["status"] = "revision_required"
                    elif role == "gap" and result["decision"] != "proceed":
                        self.state["status"] = "rejected" if result["decision"] == "stop" else "revision_required"
                    elif role == "design":
                        self._materialize_design(result)
                        self.state["status"] = "planned"
                    else:
                        self.state["status"] = "paused"
                    self.state.pop("error", None)
                    if ((self.directory / "STOP").exists()
                            and self.state["status"] not in _TERMINAL | {"planned"}):
                        self.state["status"] = "stopped"
                    self._save()
                    if self.state["status"] in _TERMINAL | {"stopped"}:
                        break
            except Exception as exc:
                return self._failure(exc)
            return self.state

    def _materialize_design(self, design):
        for experiment in design["experiments"]:
            prefix = f"experiments/{experiment['id']}/input"
            self._artifact(f"{prefix}/task.json", _json(experiment["task"]))
            for key, content in experiment["sources"].items():
                self._artifact(f"{prefix}/{key}.py", content)
        self._save()

    def _research_context(self, experiment):
        documents = self.state["documents"]
        hypothesis_ids = set(experiment["hypothesis_ids"])
        hypotheses = [h for h in documents["proposal"]["hypotheses"] if h["id"] in hypothesis_ids]
        rq_ids = {h["rq_id"] for h in hypotheses}
        context = {"questions": [q for q in documents["questions"]["candidates"] if q["id"] in rq_ids],
                "hypotheses": hypotheses,
                "experiment": {key: value for key, value in experiment.items() if key not in {"task", "sources"}},
                "instruction": "Implement candidates within this frozen research design; retain negative evidence."}

        if "agenda/config.json" in self.state["artifacts"]:
            context["execution_policy"] = {
                "clean_environment": True,
                "patience": _load(self._path("agenda/config.json"))["limits"]["patience"],
            }
        return context

    def _capture(self, experiment, campaign):
        with _lock(campaign.directory):
            state = campaign.status()
            audit = campaign.audit(state=state)
            if not audit["ok"]:
                raise _IntegrityError("Experiment evidence changed: " + "; ".join(audit["errors"]))
            prefix = f"experiments/{experiment['id']}/run"
            for relative, digest in state["artifacts"].items():
                self.state["artifacts"][f"{prefix}/{relative}"] = digest
            state_path = f"{prefix}/state.json"
            self.state["artifacts"][state_path] = _hash(self._path(state_path))
            record = {"id": experiment["id"], "hypothesis_ids": experiment["hypothesis_ids"],
                      "status": state["status"], "final_correct": False, "observations": [],
                      "state": {"path": state_path, "sha256": self.state["artifacts"][state_path]}}
            final = state.get("final") or {}
            record["final_correct"] = state["status"] == "complete" and all(
                (final.get(label) or {}).get("correct") is True for label in ("baseline", "selected"))
            for label in ("baseline", "selected"):
                for result in (final.get(label) or {}).get("evaluations", []):
                    values = _load(campaign._path(result["result"]))
                    record["observations"].append({
                        "id": f"{experiment['id']}:{label}:{result['seed']}",
                        "path": f"{prefix}/{result['result']}", "sha256": result["result_sha256"],
                        "kind": "final", "candidate": label, "seed": result["seed"],
                        "correct": values["correct"], "score": values["score"], "metrics": values["metrics"],
                    })
            self._verify()
            encoded = _json(record)
            if len(encoded.encode("utf-8")) > 2_097_152:
                raise ValueError("Experiment evidence record exceeds 2 MiB; narrow the experiment workload")
            self._artifact(f"experiments/{experiment['id']}/record.json", encoded)
            from .report import render_report
            render_report(campaign)
            return record

    def execute(self, driver):
        with _lock(self.directory):
            try:
                self._start()
            except Exception as exc:
                return self._failure(exc)
            if self.state["status"] in {"awaiting_synthesis", "complete"}:
                return self.state
            if self.state["status"] == "interrupted":
                return self.state
            if "design" not in self.state["documents"] or self.state["status"] not in {"planned", "stopped"}:
                raise ValueError("A settled, planned study is required before execution")
            try:
                self._bind(driver)
                self._stop()
                self.state["execution"] = self.state["execution"] or {"experiments": []}
                completed = {record["id"] for record in self.state["execution"]["experiments"]}
                for experiment in self.state["documents"]["design"]["experiments"]:
                    if experiment["id"] in completed:
                        continue
                    self._verify()
                    self._stop()
                    self.state.update(status="executing", pending={"phase": "execute", "experiment": experiment["id"]})
                    self._save()
                    prefix = f"experiments/{experiment['id']}"
                    run_dir = self._path(f"{prefix}/run")
                    if not (run_dir / "state.json").exists():
                        Campaign.create(self._path(f"{prefix}/input/task.json"), run_dir,
                                        research_context=self._research_context(experiment))
                    campaign = Campaign(run_dir, stop_check=self._stop, on_evaluation=self.on_evaluation)
                    state = campaign.status()
                    if not state["sealed"]:
                        state = campaign.run(_ExperimentDriver(driver, self))
                        if state["status"] == "stopped" or (self.directory / "STOP").exists():
                            self.state.update(status="stopped", pending=None)
                            self._save()
                            return self.state
                        if state["best"] is not None and state["status"] not in {"blocked", "interrupted"}:
                            campaign.finalize()
                    record = self._capture(experiment, campaign)
                    self.state["execution"]["experiments"].append(record)
                    self.state["pending"] = None
                    self._save()
                self._artifact("evidence.json", _json(self.state["execution"]))
                self.state.update(status="awaiting_synthesis", pending=None)
                self.state.pop("error", None)
                self._save()
            except Exception as exc:
                return self._failure(exc)
            return self.state

    def synthesize(self, driver):
        with _lock(self.directory):
            try:
                self._start()
            except Exception as exc:
                return self._failure(exc)
            if self.state["status"] in {"complete", "interrupted", "blocked"}:
                return self.state
            if ("evidence.json" not in self.state["artifacts"]
                    or self.state["status"] not in {"awaiting_synthesis", "limited", "stopped"}):
                raise ValueError("Settled experiment execution is required before synthesis")
            try:
                self._bind(driver)
                self.state["status"] = "synthesizing"
                self._save()
                conclusion = self._call(driver, "synthesis")
                self._artifact("conclusion.json", _json(conclusion))
                self.state["status"] = "complete"
                self.state.pop("error", None)
                self._save()
            except Exception as exc:
                return self._failure(exc)
            return self.state


class _ExperimentDriver:
    def __init__(self, driver, study):
        self.driver = driver
        self.study = study
        self.name = driver.name

    def respond(self, role, payload):
        self.study._verify()
        self.study._stop()
        return self.driver.respond(role, payload)
