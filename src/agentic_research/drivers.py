"""A portable external command protocol and an explicitly scripted demo."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from .process import run_process
from .contracts import strict_loads


class CommandDriver:
    """One fresh command per phase; stdout must contain exactly one JSON object.

    This is a protocol adapter, not a model SDK or an execution sandbox.
    Commands inherit the operator's environment and can use its credentials.
    """

    name = "external-command"

    def __init__(self, argv: list[str], timeout: float = 120):
        if not argv or any(not isinstance(arg, str) or not arg for arg in argv):
            raise ValueError("agent command must be a nonempty JSON array of nonempty strings")
        if timeout <= 0:
            raise ValueError("agent timeout must be positive")
        self.argv = argv
        self.timeout = timeout
        identity = json.dumps({"argv": argv, "timeout": timeout}, allow_nan=False, sort_keys=True)
        self.name = "external-command:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()

    def respond(self, role: str, payload: dict) -> dict:
        request = {"protocol_version": 1, "role": role, "payload": payload}
        # Do not make the campaign directory the agent's working directory.
        # This reduces accidental access, but provides no access-control boundary.
        with tempfile.TemporaryDirectory(prefix="research-agent-") as temporary:
            result = run_process(
                self.argv, Path(temporary), self.timeout,
                stdin=json.dumps(request, allow_nan=False),
            )
        if result["returncode"] != 0:
            raise RuntimeError(f"agent command exited with code {result['returncode']}")
        response = strict_loads(result["stdout"])
        if not isinstance(response, dict):
            raise ValueError("agent response must be a JSON object")
        return response


class ScriptedDemoDriver:
    """Fixed fixtures: no inference, no API calls, no claim of autonomous discovery."""

    name = "scripted-demo (no model calls)"

    def respond(self, role: str, payload: dict) -> dict:
        cycle = payload["cycle"]
        if role == "ideate":
            ideas = [
                (
                    "Invalid-output control",
                    "A candidate returning a nonfinite estimate must fail evaluation.",
                    "The evaluator accepts a nonfinite estimate as correct.",
                    "Return NaN to exercise the failure path.",
                ),
                (
                    "Median under contamination",
                    "The sample median reduces location error under positive contamination.",
                    "Mean absolute location error does not decrease against the baseline.",
                    "Replace the arithmetic mean with the sample median.",
                ),
                (
                    "Mean comparison control",
                    "Restoring the arithmetic mean loses the contamination robustness gain.",
                    "Restoring the mean improves the search score over the median.",
                    "Restore the baseline estimator for a negative comparison.",
                ),
            ]
            title, hypothesis, falsification, step = ideas[(cycle - 1) % len(ideas)]
            return {
                "title": title, "hypothesis": hypothesis, "falsification": falsification,
                "plan": [step], "rubric_ids": list(payload["task"]["rubrics"]),
            }
        if role == "implement":
            sources = [
                "def estimate(values):\n    return float('nan')\n",
                "from statistics import median\n\ndef estimate(values):\n    return median(values)\n",
                "def estimate(values):\n    return sum(values) / len(values)\n",
            ]
            return {"source": sources[(cycle - 1) % len(sources)]}
        if role == "review":
            return {
                "accepted": payload["evaluation"]["correct"],
                "rationale": (
                    "Scripted protocol review checks evaluator correctness only. "
                    "It is not an independent scientific assessment of the hypothesis."
                ),
            }
        raise ValueError(f"unknown phase: {role}")
