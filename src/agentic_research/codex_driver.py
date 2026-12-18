"""Explicit Codex CLI adapter. Each request starts a fresh read-only session."""

import json
from pathlib import Path
import tempfile

from .contracts import finite, strict_loads
from .llm import _prompt
from .process import run_process


class CodexDriver:
    """Use the installed CLI's existing model and authentication settings."""

    def __init__(self, *, timeout=120):
        if not finite(timeout) or timeout <= 0:
            raise ValueError("Codex timeout must be positive and finite")
        self.timeout = float(timeout)
        self.name = f"codex-exec:default:v1:timeout={self.timeout}"

    def respond(self, role: str, payload: dict) -> dict:
        envelope = {"protocol_version": 1, "role": role, "payload": payload}
        prompt = (
            _prompt(role, payload)
            + "\nUse only the following JSON input. Do not call tools or read files.\n"
            + json.dumps(envelope, ensure_ascii=False, allow_nan=False)
        )
        argv = ["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                "--sandbox", "read-only", "--color", "never", "-"]
        with tempfile.TemporaryDirectory(prefix="research-codex-") as directory:
            try:
                result = run_process(argv, Path(directory), self.timeout, stdin=prompt)
            except FileNotFoundError:
                raise RuntimeError("Codex CLI unavailable. Install codex and check PATH.") from None

        # CLI output can include the prompt, local paths and provider diagnostics.
        if result["returncode"] != 0:
            raise RuntimeError(f"Codex exited with code {result['returncode']}. Check CLI setup and login.")
        try:
            response = strict_loads(result["stdout"])
            if not isinstance(response, dict):
                raise ValueError
        except (ValueError, RecursionError):
            raise ValueError("Codex must return one JSON object on stdout") from None
        return response
