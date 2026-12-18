"""One research run from source snapshots to an evidence-linked working draft."""

from __future__ import annotations

import ast
from pathlib import Path

from .agenda import screen
from .core import _load, _lock
from .study import Study
from .study_report import render_study_report


def limits(cycles=3, evaluations=32, patience=0):
    if type(cycles) is not int or cycles < 1 or type(evaluations) is not int or evaluations < 4:
        raise ValueError("Allow at least one cycle and four evaluations")
    if type(patience) is not int or patience < 0:
        raise ValueError("Patience must be a nonnegative integer")
    return {"max_total_cycles": cycles, "max_total_evaluations": evaluations,
            "max_seconds_per_evaluation": 30, "patience": patience}


def _check_scores(source):
    """Catch evaluators that copy an example numeric score instead of writing a measurement."""
    scores = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            scores.extend(value for key, value in zip(node.keys, node.values, strict=True)
                          if isinstance(key, ast.Constant) and key.value == "score")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
            scores.extend(k.value for k in node.keywords if k.arg == "score")
    if scores and all(isinstance(node, ast.Constant) for node in scores):
        raise ValueError("Evaluator only emits literal scores. Use the measured candidate performance")


def check_workload(design, bounds):
    """Cap the complete proposed workload before accepting any generated programs."""
    total_cycles = total_evals = 0
    for exp in design["experiments"]:
        for name in ("search_evaluator", "final_evaluator"):
            _check_scores(exp["sources"][name])
        task = exp["task"]
        budget = task["budget"]
        cycles = budget["cycles"]
        if (not cycles or budget["agent_calls"] < 3 * cycles
                or budget["search_evaluations"] < (cycles + 1) * len(task["search_seeds"])
                or budget["final_evaluations"] < 2 * len(task["final_seeds"])):
            raise ValueError(f"Insufficient budget for experiment {exp['id']} including final evaluation")
        if task["timeout_seconds"] > bounds["max_seconds_per_evaluation"]:
            raise ValueError("Evaluator timeout exceeds the research limit")
        total_cycles += cycles
        total_evals += budget["search_evaluations"] + budget["final_evaluations"]
    if total_cycles > bounds["max_total_cycles"] or total_evals > bounds["max_total_evaluations"]:
        raise ValueError("Proposed campaigns exceed the research cycle or evaluation limit")


class PipelineDriver:
    """Replace the questions role with a recorded panel. All other roles use the existing protocol."""

    def __init__(self, study, driver, judges, config):
        self.study = study
        self.driver = driver
        self.judges = judges
        self.config = config
        self.name = "pipeline-v1/" + driver.name

    def respond(self, role, payload):
        if role == "questions":
            return screen(self.study, payload, self.driver, self.judges, self.config)
        return self.driver.respond(role, payload)


def _finish(study):
    from .manuscript import manuscript_text
    with _lock(study.directory):
        study._start()
        if study.state["status"] == "complete" and "manuscript.md" not in study.state["artifacts"]:
            study._artifact("manuscript.md", manuscript_text(study))
            study._save()


def research(directory, driver, *, brief=None, judges=None, execute=False, bounds=None, seed=42,
             retrieval=None, design_note=None):
    """Start from brief or resume a planned run. Resume never repeats the screening panel."""
    if brief is not None:
        panel = judges or [driver] * 3
        if len(panel) != 3:
            raise ValueError("Specify three judges or use the default three calls")
        bounds = bounds or limits()
        config = {"limits": bounds, "seed": seed, "proposer": driver.name,
                  "judges": [getattr(j, "model", j.name) for j in panel]}
        if design_note is not None:
            if not isinstance(design_note, str) or not design_note.strip() or len(design_note) > 4096:
                raise ValueError("Use 1 to 4096 characters for a design note")
            config["design_note"] = design_note
        if retrieval is not None:
            config["retrieval"] = retrieval
        study = Study.create(brief, directory)
        adapter = PipelineDriver(study, driver, panel, config)
        state = study.plan(adapter)
    else:
        study = Study(directory)
        if _load(study.state_path).get("kind") != "study":
            raise ValueError("Resume expects a study directory, not a campaign")
        if not study.audit()["ok"]:
            raise ValueError("Study audit failed. Check retained artifacts before resuming")
        state = study.status()
        if "agenda/config.json" not in state["artifacts"]:
            raise ValueError("Resume requires a screened research run")
        adapter = PipelineDriver(study, driver, [], _load(study.directory / "agenda/config.json"))
        if state["driver"] != adapter.name:
            raise ValueError("Resume with the original research driver and model settings")
        if state["status"] in {"planning", "executing", "synthesizing"}:
            raise ValueError("Uncertain dispatch. Inspect the study before starting another run")
        if state["status"] == "stopped" and "design" not in state["documents"]:
            if "questions" not in state["documents"]:
                raise ValueError("Incomplete screening cannot be replayed. Start a new run")
            state = study.plan(adapter)

    if execute and state["status"] in {"planned", "stopped", "awaiting_synthesis"}:
        if state["used"]["agent_calls"] >= state["budget"]["agent_calls"]:
            raise ValueError("The brief must reserve six Study calls to include synthesis. No experiments dispatched.")
        if "design" in state["documents"] and "evidence.json" not in state["artifacts"]:
            state = study.execute(adapter)
        if state["status"] in {"stopped", "awaiting_synthesis"} and "evidence.json" in state["artifacts"]:
            state = study.synthesize(adapter)
    if state["status"] == "complete":
        _finish(study)
    return study.status(), render_study_report(study)


class ReplayPanel:
    """Three scripted ballots demonstrate the mechanics. Only the rTaste outcomes are empirical."""

    def __init__(self, driver):
        self.base = driver
        self.name = "scripted-panel/" + driver.name

    def respond(self, role, payload):
        if role == "agenda":
            q = self.base.respond("questions", {})["candidates"][0]
            shared = {"source_ids": ["rtaste"], "quote": self.base.respond("literature", {})["works"][0]["quote"]}
            return {"cards": [
                {**shared, **{k: q[k] for k in ("id", "question", "importance", "feasibility")},
                 "gap": "A pooled ranking leaves transfer across papers untested.",
                 "mechanism": "A pre-execution signal could identify experiments worth a limited slot.",
                 "alternative": "An advantage may reflect one source paper or registration order.",
                 "test": "Select on four papers, then freeze the winner for a three-paper comparison.",
                 "consequence": "If the rule loses, avoid relying on the pooled ordering."},
                {**shared, "id": "RQ2", "question": "Will expert scientists agree with the value labels?",
                 "importance": "Independent assessment would validate a decision to use model ratings.",
                 "gap": "Only model ratings are supplied.", "mechanism": "Expertise may change what counts.",
                 "alternative": "Model and expert preferences may align.",
                 "test": "Obtain blinded expert ratings on the same proposals.",
                 "consequence": "Disagreement would limit the use of automated labels.",
                 "feasibility": "Requires unavailable human reviews."},
                {**shared, "id": "RQ3", "question": "Do the rankings predict long-term adoption?",
                 "importance": "Labs might allocate resources using predicted uptake.",
                 "gap": "The archive lacks adoption data.", "mechanism": "Useful ideas may spread faster.",
                 "alternative": "Visibility could drive adoption.", "test": "Track independent reuse over time.",
                 "consequence": "Poor prediction would discourage ranking by expected uptake.",
                 "feasibility": "Requires unavailable longitudinal observations."},
            ]}
        if role == "judge":
            # Only one of these fixed questions can be tested using the archive alone.
            ranking = sorted(payload["cards"], key=lambda k: payload["cards"][k]["feasibility"].startswith(
                "Requires unavailable"))
            return {"ranking": ranking, "fund": ranking[:1],
                    "objection": "Scripted panel. The archive cannot establish prospective validity.",
                    "test": "Hold out entire seed papers and compare against uniform selection."}
        return self.base.respond(role, payload)


def replay(directory: Path, objective="good_bno"):
    from .taste import taste_inputs
    brief, driver = taste_inputs(objective)
    return research(directory, ReplayPanel(driver), brief=brief, execute=True, bounds=limits(cycles=4))
