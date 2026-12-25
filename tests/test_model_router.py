"""No outbound traffic: HTTP responses are injected below each provider SDK."""

import io
import json
import sqlite3
from unittest.mock import Mock

import pytest

from agentic_research import llm
from agentic_research.budget import Budget, BudgetExceeded
from agentic_research.model_router import ModelRouter


def config():
    return {
        "profiles": {name: dict(provider="compatible", model=f"model-{name}",
                                base_url=f"https://{name}.example/v1", api_key_env=f"KEY_{name}",
                                input_per_million=1.5, output_per_million=5, max_output_tokens=100)
                     for name in "abc"},
        "default": "a", "roles": {"design": "c"}, "judges": ["a", "b", "c"],
    }


def response(content="{}", usage=True):
    payload = {"model": "snapshot", "choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
    if usage:
        payload["usage"] = {"prompt_tokens": 11, "completion_tokens": 12}
    reply = io.BytesIO(json.dumps(payload).encode())
    reply.status = 200
    return reply


@pytest.fixture
def send(monkeypatch):
    for name in "abc":
        monkeypatch.setenv(f"KEY_{name}", f"synthetic-{name}")
    transport = Mock()
    monkeypatch.setattr(llm, "HTTPSConnection", transport)
    return transport


def test_router_refuses_simulated_allowance(tmp_path, send):
    with pytest.raises(ValueError, match="simulated"):
        ModelRouter(config(), Budget(tmp_path, cap=1_000_000, simulated=True))
    send.assert_not_called()


def test_role_and_panel_routes_stable_across_restarts(tmp_path, send):
    calls = []
    ledger = Budget(tmp_path, cap=1_000_000)
    cfg = config()
    router = ModelRouter(cfg, ledger, lambda kind, message, **fields: calls.append((kind, fields)))
    send.return_value.getresponse.side_effect = [response() for _ in range(5)]
    for i, name in enumerate("abc", 1):
        assert router.judge(i).respond("judge", {"instructions": "Rank."}) == {}
        send.assert_called_with(f"{name}.example", None, timeout=120)
        request = send.return_value.request.call_args
        assert request.kwargs["headers"]["Authorization"] == f"Bearer synthetic-{name}"
        body = json.loads(request.kwargs["body"])
        assert body["max_completion_tokens"] == 100
        assert body["model"] == f"model-{name}"
    router.respond("design", {})
    send.assert_called_with("c.example", None, timeout=120)
    router.respond("literature", {})
    send.assert_called_with("a.example", None, timeout=120)
    assert ledger.summary()["spent"] == 5 * 77  # ceil(11 * 1.5 + 12 * 5)
    assert ledger.summary()["tokens"] == 115
    assert [kind for kind, _ in calls] == ["budget.reserved", "budget.settled"] * 5
    assert ModelRouter(cfg, Budget.open(tmp_path)).name == router.name
    cfg["profiles"]["b"]["output_per_million"] = 10
    with pytest.raises(ValueError, match="changed"):
        ModelRouter(cfg, ledger)
    assert "synthetic-" not in str(calls)
    assert b"synthetic-" not in ledger.path.read_bytes()


def test_credential_variable_cannot_route_to_two_destinations(tmp_path):
    routes = config()
    routes["profiles"]["b"]["api_key_env"] = "KEY_a"
    with pytest.raises(ValueError, match="different destinations"):
        ModelRouter(routes, Budget(tmp_path, cap=1))


def test_invalid_json_charged_then_timeout_blocks_repeat(tmp_path, send):
    ledger = Budget(tmp_path, cap=500_000)
    router = ModelRouter(config(), ledger)
    send.return_value.getresponse.side_effect = [response("{"), TimeoutError()]
    with pytest.raises(ValueError, match="complete JSON"):
        router.respond("review", {})
    assert ledger.summary()["spent"] == 77
    with pytest.raises(RuntimeError, match="timed out"):
        router.respond("review", {})
    assert ledger.summary()["unknown"] > 0
    with pytest.raises(BudgetExceeded, match="Unresolved"):
        ModelRouter(config(), Budget.open(tmp_path)).respond("review", {})
    assert send.call_count == 2


def test_missing_judge_key_blocks_even_first_proposal(tmp_path, send, monkeypatch):
    monkeypatch.delenv("KEY_c")
    ledger = Budget(tmp_path, cap=500_000)
    router = ModelRouter(config(), ledger)
    with pytest.raises(ValueError, match="profile c"):
        router.respond("agenda", {"instructions": "Generate."})
    send.assert_not_called()
    assert ledger.summary()["requests"] == 0


def test_same_routes_on_other_budget_have_a_different_resume_identity(tmp_path):
    first = ModelRouter(config(), Budget(tmp_path / "first", cap=500_000))
    second = ModelRouter(config(), Budget(tmp_path / "second", cap=500_000))
    assert first.name != second.name


def test_preflight_does_not_dispatch_and_missing_usage_is_not_free(tmp_path, send):
    ledger = Budget(tmp_path, cap=250_000)
    router = ModelRouter({**config(), "role_limits": {"design": 100}}, ledger)
    with pytest.raises(BudgetExceeded):
        router.respond_capped("literature", {}, 100)
    with pytest.raises(BudgetExceeded):
        router.respond("design", {})
    send.assert_not_called()
    assert not ledger.summary()["requests"]
    send.return_value.getresponse.return_value = response(usage=False)
    router.respond("literature", {})
    assert ledger.summary()["unknown"] > 0


@pytest.mark.parametrize("change", [
    {"provider": "oops"}, {"api_key_env": "OPENAI_API_KEY"}, {"api_key": "plaintext"},
    {"input_per_million": -2}, {"max_output_tokens": None}, {"timeout": 0}, {"base_url": "http://example.org"},
])
def test_bad_profile_rejected_before_reserving(tmp_path, change):
    cfg = config()
    cfg["profiles"]["b"].update(change)
    with pytest.raises(ValueError):
        ModelRouter(cfg, Budget(tmp_path, cap=1))


@pytest.mark.parametrize("provider,key_header,model,fixture", [
    ("openai", "authorization", "gpt-4o", {
        "object": "chat.completion", "created": 1234500000, "id": "response-id", "model": "gpt-4o",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 13, "completion_tokens": 7, "total_tokens": 20},
    }),
    ("anthropic", "authorization", "claude-sonnet-5-5", {
        "type": "message", "id": "response-id", "model": "claude-sonnet-5-5", "role": "assistant",
        "stop_reason": "end_turn", "content": [{"type": "text", "text": "{}"}],
        "usage": {"input_tokens": 13, "output_tokens": 7},
    }),
    ("google", "x-goog-api-key", "gemini-3.5-flash-lite", {
        "modelVersion": "gemini-3.5-flash-lite",
        "candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": "{}"}]}}],
        "usageMetadata": {"promptTokenCount": 13, "candidatesTokenCount": 7, "totalTokenCount": 20},
    }),
])
def test_native_provider_one_wire_attempt(tmp_path, monkeypatch, provider, key_header, model, fixture):
    pytest.importorskip("pydantic_ai")
    httpx2 = pytest.importorskip("httpx2")
    pytest.importorskip({"google": "google.genai"}.get(provider, provider))
    outbound = []

    async def respond(self, request):
        outbound.append(request)
        if len(outbound) == 1:
            return httpx2.Response(200, json=fixture)
        return httpx2.Response(503, json={"error": {"message": "synthetic-credential"}})

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setenv("MODEL_SECRET", "synthetic-credential")
    profile = dict(provider=provider, model=model, api_key_env="MODEL_SECRET",
                   input_per_million=1, output_per_million=5, max_output_tokens=150)
    ledger = Budget(tmp_path, cap=1_000_000)
    router = ModelRouter({"profiles": {"main": profile}, "default": "main"}, ledger)
    assert router.respond("review", {}) == {}
    assert outbound[0].headers.get(key_header, outbound[0].headers.get("x-api-key", "")).endswith(
        "synthetic-credential"
    )
    assert ledger.summary()["spent"] == 48
    assert ledger.summary()["tokens"] == 20
    with sqlite3.connect(ledger.path) as db:
        assert json.loads(db.execute("SELECT usage FROM settlements").fetchone()[0])["catalog_micro_usd"] > 0
    db.close()
    with pytest.raises(ValueError, match="Native model request") as error:
        router.respond("review", {})
    assert "synthetic-credential" not in str(error.value)
    assert len(outbound) == 2
    assert ledger.summary()["unknown"] > 0
    assert b"synthetic-credential" not in ledger.path.read_bytes()
