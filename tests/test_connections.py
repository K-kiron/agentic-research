"""Loopback and hosted model setup without credentials or provider traffic."""

import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agentic_research import llm, model_router
from agentic_research.budget import Budget
from agentic_research.connections import make_routes, probe
from agentic_research.model_router import ModelRouter
from agentic_research.native_models import NativeDriver


def profile(**changes):
    return dict(id="reader", provider="compatible", model="example", key="test-key-a",
                base_url="https://example.org/v1", input_per_million=1.5, output_per_million=5,
                max_output_tokens=512) | changes


def reply(content='{"ok":true}', usage=True):
    data = {"model": "untrusted-response", "choices": [{"message": {"content": content}}]}
    if usage:
        data["usage"] = {"prompt_tokens": 11, "completion_tokens": 12}
    value = io.BytesIO(json.dumps(data).encode())
    value.status = 200
    return value


@pytest.fixture
def http(monkeypatch):
    connection = Mock()
    monkeypatch.setattr(llm, "HTTPSConnection", connection)
    monkeypatch.setattr(llm, "HTTPConnection", connection)
    return connection


def test_profile_selection_uses_memory_only_for_probe_and_research(tmp_path, http, monkeypatch):
    ledger = Budget(tmp_path, cap=50_000)
    profiles = [profile(), profile(id="judge", model="second", key="test-key-b"),
                profile(id="local", base_url="http://127.0.0.1:8000/v1", key="")]
    config, keys = make_routes(profiles)
    assert config["judges"] == ["reader", "judge", "local"]
    assert "test-key" not in json.dumps(config)
    for spec in config["profiles"].values():
        monkeypatch.setenv(spec["api_key_env"], "ambient-key")
    http.return_value.getresponse.side_effect = [reply() for _ in range(4)]
    result = probe(profiles[0], ledger)
    assert result["ok"] and result["tokens"] == 23 and result["cost"] == 77 and result["latency_ms"] >= 0
    assert ledger.receipts()[0]["role"] == "connection"
    assert ledger.summary()["spent"] == 77
    # Probes do not bind the router. The chosen roster may include other profiles.
    router = ModelRouter(config, ledger, credentials=keys)
    router.preflight_members([{"profile": p["id"]} for p in profiles])
    for index in range(1, 4):
        router.judge(index).respond("judge", {"instructions": "Rank."})
    requests = http.return_value.request.call_args_list
    assert [call.kwargs["headers"].get("Authorization") for call in requests] == [
        "Bearer test-key-a", "Bearer test-key-a", "Bearer test-key-b", None]
    assert json.loads(requests[0].kwargs["body"])["max_completion_tokens"] == 128
    assert json.loads(requests[1].kwargs["body"])["max_completion_tokens"] == 512
    assert ledger.summary()["spent"] == 4 * 77
    assert b"test-key" not in ledger.path.read_bytes()
    assert "test-key" not in str(router.public_profiles())


@pytest.mark.parametrize("provider", ["google", "anthropic", "openai"])
def test_native_session_uses_one_scoped_key(tmp_path, provider, monkeypatch):
    supplied = []

    async def send(self, system, request, key):
        supplied.append((self.provider, key))
        self.usage["requests"] = 1
        usage = SimpleNamespace(input_tokens=10, output_tokens=3)
        return SimpleNamespace(usage=usage, model_name="untrusted-response", text='{"ok":true}', finish_reason="stop")

    monkeypatch.setattr(model_router, "find_spec", lambda name: True)
    monkeypatch.setattr(NativeDriver, "_send", send)
    monkeypatch.setattr(NativeDriver, "_catalog_estimate", lambda *_: None)
    item = profile(provider=provider, base_url="")
    cfg, keys = make_routes([item])
    assert cfg["judges"] == ["reader"] * 3
    budget = Budget(tmp_path, cap=10_000)
    assert probe(item, budget)["cost"] == 30
    ModelRouter(cfg, budget, credentials=keys).respond("review", {})
    assert supplied == [(provider, item["key"])] * 2
    assert b"test-key" not in budget.path.read_bytes()


@pytest.mark.parametrize("change", [
    {"provider": "unknown"}, {"provider": "openai"}, {"key": ""}, {"key": "secret\nvalue"},
    {"base_url": "https://user@example.org"}, {"base_url": "https://example.org?key=x"},
    {"base_url": "https://example.org/test-key-a"}, {"base_url": "http://example.org"},
    {"base_url": "https://example.org/test%2Dkey-a"},
    {"base_url": "https://example.org/test%2Dkey-b", "key": "test%2Dkey-b"},
    {"model": "test-key-a"}, {"id": "test-key-a"}, {"id": "bad name"}, {"model": ""},
    {"input_per_million": None}, {"output_per_million": -1}, {"max_output_tokens": 0},
    {"api_key_env": "PRIVATE"},
])
def test_invalid_settings_never_reserve_or_send(tmp_path, change, http):
    budget = Budget(tmp_path, cap=10_000)
    with pytest.raises(ValueError) as error:
        probe(profile(**change), budget)
    assert "test-key" not in str(error.value)
    http.assert_not_called()
    assert budget.summary()["requests"] == 0


def test_no_duplicate_or_ambient_routes(tmp_path, http, monkeypatch):
    with pytest.raises(ValueError):
        make_routes([profile(), profile()])
    with pytest.raises(ValueError):
        make_routes([profile(), profile(id="second", key="another", model="test-key-a")])
    cfg, _ = make_routes([profile()])
    monkeypatch.setenv(cfg["profiles"]["reader"]["api_key_env"], "ambient-key")
    for credentials in ({}, {"reader": None}, {"reader": ""}):
        with pytest.raises(ValueError):
            ModelRouter(cfg, Budget(tmp_path, cap=1_000_000), credentials=credentials).respond("review", {})
    http.assert_not_called()


def test_probe_requires_real_allowance_and_preserves_holdback(tmp_path, http):
    for budget in (Budget(tmp_path / "demo", cap=10_000, simulated=True),
                   Budget(tmp_path / "small", cap=10_000, holdback=9_999)):
        with pytest.raises(ValueError):
            probe(profile(), budget)
        assert budget.summary()["requests"] == 0
    http.assert_not_called()


def test_probe_failure_is_sanitized_and_uncertain_cost_blocks_retry(tmp_path, http):
    budget = Budget(tmp_path, cap=50_000)
    http.return_value.getresponse.side_effect = [
        reply('{"ok":false}'), reply('{"error":"test-key-a"}'), reply(usage=False)]
    for _ in range(4):
        with pytest.raises(ValueError) as error:
            probe(profile(), budget)
        assert "test-key" not in str(error.value)
    assert budget.summary()["spent"] == 154
    assert budget.summary()["unknown"] > 0
    assert http.call_count == 3
    assert b"test-key" not in budget.path.read_bytes()
    assert b"untrusted-response" not in budget.path.read_bytes()


def test_explicit_refusal_can_be_fixed_without_pin_or_duplicate_charge(tmp_path, http):
    budget = Budget(tmp_path, cap=10_000)
    rejection = reply('{"error":"test-key-a"}')
    rejection.status = 401
    http.return_value.getresponse.side_effect = [rejection, reply(), TimeoutError("test-key-b")]
    with pytest.raises(ValueError, match="认证失败"):
        probe(profile(), budget)
    assert not budget.unresolved()
    assert budget.summary()["spent"] == 0
    assert probe(profile(key="test-key-b"), budget)["ok"]
    with pytest.raises(ValueError, match="待核对") as error:
        probe(profile(key="test-key-b"), budget)
    assert "test-key" not in str(error.value)
    assert budget.summary()["spent"] == 77
    assert len(budget.unresolved()) == 1
    assert http.call_count == 3
