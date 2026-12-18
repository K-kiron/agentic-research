import json

import pytest

from agentic_research import codex_driver
from agentic_research.codex_driver import CodexDriver


def test_codex_uses_fresh_ephemeral_sessions_and_stdin(monkeypatch):
    calls = []

    def run(argv, cwd, timeout, *, stdin):
        assert argv == ["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                        "--sandbox", "read-only", "--color", "never", "-"]
        assert cwd.is_dir() and not list(cwd.iterdir())
        assert timeout == 45
        calls.append((cwd, stdin))
        return {"returncode": 0, "stdout": '{"accepted": false, "rationale": "invalid"}\n',
                "stderr": "private transcript"}

    monkeypatch.setattr(codex_driver, "run_process", run)
    driver = CodexDriver(timeout=45)
    assert driver.name == CodexDriver(timeout=45.0).name != CodexDriver().name
    payload = {"topic": "研究方向\nsecond line"}
    assert driver.respond("review", payload) == {"accepted": False, "rationale": "invalid"}
    assert "Role: review" in calls[0][1] and "Example shape" in calls[0][1]
    assert json.loads(calls[0][1].splitlines()[-1]) == {
        "protocol_version": 1, "role": "review", "payload": payload}
    driver.respond("judge", {"instructions": "Rank by value"})
    assert "Rank by value" in calls[1][1] and calls[1][0] != calls[0][0]
    assert not any(cwd.exists() for cwd, _ in calls)


@pytest.mark.parametrize("timeout", [None, False, 0, -1, float("nan"), float("inf")])
def test_codex_bad_timeout(timeout):
    with pytest.raises(ValueError, match="timeout"):
        CodexDriver(timeout=timeout)


@pytest.mark.parametrize("reply", ['[]', '{} {}', '{"x": NaN}', '{"private":0,"private":1}', 'private'])
def test_codex_refuses_malformed_output(monkeypatch, reply):
    monkeypatch.setattr(codex_driver, "run_process",
                        lambda *a, **kw: {"returncode": 0, "stdout": reply, "stderr": "private"})
    with pytest.raises(ValueError, match="JSON object") as exc:
        CodexDriver().respond("design", {})
    assert "private" not in str(exc.value)


def test_codex_failures(monkeypatch):
    def missing(*a, **kw):
        raise FileNotFoundError

    monkeypatch.setattr(codex_driver, "run_process", missing)
    with pytest.raises(RuntimeError, match="PATH"):
        CodexDriver().respond("questions", {})
    monkeypatch.setattr(codex_driver, "run_process",
                        lambda *a, **kw: {"returncode": 1, "stdout": "{}", "stderr": "private"})
    with pytest.raises(RuntimeError, match="code 1") as exc:
        CodexDriver().respond("questions", {})
    assert "private" not in str(exc.value)
