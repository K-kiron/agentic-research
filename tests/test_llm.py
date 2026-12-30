"""No network calls. Model responses are injected at the HTTP transport boundary."""

import io
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from agentic_research import llm
from agentic_research.llm import ChatDriver
from agentic_research.research_demo import ScriptedStudyDriver
from agentic_research.study import Study

LOCAL = "http://127.0.0.1:11434/v1/"
DEFAULT = "https://api.openai.com/v1"


def reply(content, status=200, finish="stop", usage=None):
    message = {"role": "assistant", "content": content}
    body = {"choices": [{"message": message, "finish_reason": finish}]}
    if usage is not None:
        body["usage"] = usage
    response = io.BytesIO(json.dumps(body).encode())
    response.status = status
    return response


@pytest.fixture
def http(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(llm, "HTTPConnection", transport)
    monkeypatch.setattr(llm, "HTTPSConnection", transport)
    return transport


def test_chat_drives_study_and_campaign_with_simulated_responses(http, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "private-key-for-test")
    driver = ChatDriver(base_url=DEFAULT, model="simulated")
    roles = []

    def simulate():
        http.assert_called_with("api.openai.com", None, timeout=120)
        call = http.return_value.request.call_args
        assert call.args == ("POST", "/v1/chat/completions")
        assert call.kwargs["headers"]["Authorization"] == "Bearer private-key-for-test"
        body = json.loads(call.kwargs["body"])
        assert body["model"] == "simulated"
        assert body["response_format"] == {"type": "json_object"}
        system, user = body["messages"]
        assert (system["role"], user["role"]) == ("system", "user")
        request = json.loads(user["content"])
        role = request["role"]
        assert "Role: " + role in system["content"]
        assert "Example shape:" in system["content"]
        if role == "design":
            assert "--candidate" in system["content"]
        roles.append(role)
        result = ScriptedStudyDriver().respond(role, request["payload"])
        return reply(json.dumps(result))

    http.return_value.getresponse.side_effect = simulate
    brief = Path(llm.__file__).parent / "fixtures" / "study-brief.json"
    folder = tmp_path / "run"
    study = Study.create(brief, folder)
    assert study.plan(driver)["status"] == "planned"
    assert study.execute(driver)["status"] == "awaiting_synthesis"
    assert study.synthesize(driver)["status"] == "complete"
    assert study.audit()["ok"]
    assert roles == ["questions", "literature", "gap", "proposal", "design",
                     *(["ideate", "implement", "review"] * 3), "synthesis"]
    assert all(b"private-key-for-test" not in file.read_bytes() for file in folder.rglob("*") if file.is_file())


@pytest.mark.parametrize("role", ["agenda", "judge", "manuscript"])
@pytest.mark.parametrize("url", [LOCAL, "https://example.org/v1"])
def test_other_hosts_get_no_default_key_or_history(http, monkeypatch, role, url):
    monkeypatch.setenv("OPENAI_API_KEY", "default-provider-secret")
    driver = ChatDriver(base_url=url, model="local")
    http.return_value.getresponse.return_value = reply('{"ok": true}')
    payload = {"instructions": "Return {ok: boolean}", "content": "研究"}
    assert driver.respond(role, payload) == {"ok": True}
    call = http.return_value.request.call_args
    assert "Authorization" not in call.kwargs["headers"]
    assert call.args == ("POST", "/v1/chat/completions")
    messages = json.loads(call.kwargs["body"])["messages"]
    assert len(messages) == 2
    assert json.loads(messages[1]["content"]) == {"protocol_version": 1, "role": role, "payload": payload}
    http.return_value.close.assert_called_once()


def test_identity_and_custom_authorization(http, monkeypatch):
    options = dict(base_url=LOCAL, model="example", api_key_env="TEST_LLM_KEY")
    monkeypatch.delenv("TEST_LLM_KEY", raising=False)
    driver = ChatDriver(**options)
    with pytest.raises(ValueError, match="environment"):
        driver.respond("review", {})
    http.assert_not_called()
    monkeypatch.setenv("TEST_LLM_KEY", "dedicated-test-secret")
    assert ChatDriver(**options).name == driver.name == driver.identity
    assert ChatDriver(**options, timeout=10).name != driver.name
    assert ChatDriver(base_url=LOCAL, model="example").name != driver.name
    assert ChatDriver(**{**options, "model": "different"}).name != driver.name
    http.return_value.getresponse.return_value = reply('{"ok": true}')
    driver.respond("review", {})
    assert http.return_value.request.call_args.kwargs["headers"]["Authorization"] == "Bearer dedicated-test-secret"
    assert "dedicated-test-secret" not in str(vars(driver))


@pytest.mark.parametrize("options", [
    {"base_url": "http://example.com/v1"}, {"base_url": "http://localhost.example.com/"},
    {"base_url": "https://user:password@example.org"}, {"base_url": "https://example.org/?key=abc"},
    {"base_url": "https://example.org:65536"}, {"base_url": "https://example.org#fragment"},
    {"base_url": "https://example.org/\r\n"}, {"base_url": "file:///v1"}, {"api_key_env": "KEY=abc"},
    {"model": " "}, {"timeout": 0}, {"timeout": float("nan")}, {"timeout": float("inf")},
    {"max_output_tokens": 0}, {"max_output_tokens": -1}, {"max_output_tokens": True}, {"max_output_tokens": 1.5},
])
def test_bad_configuration(options):
    with pytest.raises(ValueError):
        ChatDriver(**{**dict(base_url=LOCAL, model="model"), **options})


@pytest.mark.parametrize("content", ["", "[]", "null", '{"a":1,"a":2}', '{"x":1e999}', '{"echo":"test-secret"}'])
def test_invalid_completions_are_not_returned(http, monkeypatch, content):
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    http.return_value.getresponse.return_value = reply(content)
    with pytest.raises(ValueError, match="one complete JSON object") as error:
        ChatDriver(base_url=DEFAULT, model="example").respond("ideate", {})
    assert "test-secret" not in str(error.value)


@pytest.mark.parametrize("status", [302, 401, 429, 503])
def test_http_errors_are_sanitized_and_never_retried_or_redirected(http, status):
    http.return_value.getresponse.return_value = reply("private-material", status)
    with pytest.raises(RuntimeError, match=f"HTTP {status}") as error:
        ChatDriver(base_url=LOCAL, model="example").respond("review", {})
    assert "private-material" not in str(error.value)
    http.return_value.request.assert_called_once()
    http.return_value.close.assert_called_once()


def test_limits_and_transport_error(http, monkeypatch):
    connection = http.return_value
    driver = ChatDriver(base_url=LOCAL, model="example")
    connection.getresponse.return_value = reply('{"result": true}', finish="length")
    with pytest.raises(ValueError, match="complete"):
        driver.respond("review", {})
    monkeypatch.setattr(llm, "_MAX_BYTES", 8)
    connection.getresponse.return_value = reply("{}")
    with pytest.raises(ValueError, match="exceeds"):
        driver.respond("review", {})
    connection.request.side_effect = TimeoutError("private-material")
    with pytest.raises(RuntimeError, match="timed out") as error:
        driver.respond("review", {})
    assert "private-material" not in str(error.value)
    assert connection.close.call_count == 3


@pytest.mark.parametrize("enabled,bypassed", [(True, False), (True, True), (False, False)])
def test_https_proxy_is_opt_in_and_respects_bypass(http, monkeypatch, enabled, bypassed):
    monkeypatch.setattr(llm, "getproxies", lambda: {"https": "http://proxy.example:3128"})
    monkeypatch.setattr(llm, "proxy_bypass", lambda host: bypassed)
    driver = ChatDriver(base_url="https://example.org:8443/v1", model="example", use_env_proxy=enabled)
    http.return_value.getresponse.return_value = reply("{}")
    driver.respond("review", {})
    if enabled and not bypassed:
        http.assert_called_once_with("proxy.example", 3128, timeout=120)
        http.return_value.set_tunnel.assert_called_once_with("example.org", 8443)
    else:
        http.assert_called_once_with("example.org", 8443, timeout=120)
        http.return_value.set_tunnel.assert_not_called()
    assert "max_completion_tokens" not in json.loads(http.return_value.request.call_args.kwargs["body"])


@pytest.mark.parametrize("proxy", ["http://user:secret@proxy.example", "https://proxy.example", "http://host/path"])
def test_invalid_proxy_fails_before_request(http, monkeypatch, proxy):
    monkeypatch.setattr(llm, "getproxies", lambda: {"https": proxy})
    monkeypatch.setattr(llm, "proxy_bypass", lambda host: False)
    driver = ChatDriver(base_url="https://example.org/v1", model="example", use_env_proxy=True)
    with pytest.raises(ValueError, match="CONNECT proxy") as error:
        driver.respond("review", {})
    assert "secret" not in str(error.value)
    http.assert_not_called()
    assert driver.usage["requests"] == 0


def test_token_limit_and_usage_include_truncated_completions(http):
    driver = ChatDriver(base_url=LOCAL, model="example", max_output_tokens=64)
    assert driver.name != ChatDriver(base_url=LOCAL, model="example").name
    http.return_value.getresponse.side_effect = [
        reply("{}", usage={"prompt_tokens": 12, "completion_tokens": 3}),
        reply("{", finish="length", usage={"prompt_tokens": 6, "completion_tokens": 64}),
        reply("{}", usage={"prompt_tokens": True, "completion_tokens": 3}),
        reply("{}", usage={"prompt_tokens": 7, "completion_tokens": -1}),
        reply("{}"),
        reply("{}", status=503),
    ]
    driver.respond("review", {})
    with pytest.raises(ValueError, match="complete"):
        driver.respond("review", {})
    for _ in range(3):
        assert driver.respond("review", {}) == {}
    with pytest.raises(RuntimeError, match="HTTP 503"):
        driver.respond("review", {})
    assert driver.usage == {"requests": 6, "reported_requests": 2, "prompt_tokens": 18, "completion_tokens": 67}
    for call in http.return_value.request.call_args_list:
        assert json.loads(call.kwargs["body"])["max_completion_tokens"] == 64


@pytest.mark.parametrize("role", ["agenda", "literature"])
def test_indexed_quotes_expand_only_within_the_requested_source(http, role):
    driver = ChatDriver(base_url=LOCAL, model="test")
    payload = {"instructions": "Quote one source.", "sources": {
        "one": {"text": "Short line. Exact  spacing matters.\nMore text."},
        "two": {"text": "A different claim."},
    }}
    field, entry = ("cards", {"source_ids": ["one"]}) if role == "agenda" else ("works", {"source_id": "one"})
    http.return_value.getresponse.return_value = reply(json.dumps({field: [{**entry, "quote": "@1.2"}]}))
    assert driver.respond(role, payload)[field][0]["quote"] == "Exact  spacing matters."
    assert isinstance(payload["sources"]["one"]["text"], str)
    envelope = json.loads(http.return_value.request.call_args.kwargs["body"])
    supplied = json.loads(envelope["messages"][1]["content"])["payload"]
    for sid, row in supplied["sources"].items():
        assert all(span in payload["sources"][sid]["text"] for span in row["text"].values())
    http.return_value.getresponse.return_value = reply(json.dumps({field: [{**entry, "quote": "@2.1"}]}))
    with pytest.raises(ValueError, match="first referenced source"):
        driver.respond(role, payload)


def test_research_cli_tallies_panel_requests_even_on_abstention(http, tmp_path, capsys):
    from agentic_research.cli import main
    from agentic_research.pipeline import ReplayPanel
    from agentic_research.taste import taste_inputs

    brief, scripted = taste_inputs()
    cards = ReplayPanel(scripted).respond("agenda", {})
    vote = {"ranking": ["A", "B", "C"], "fund": [], "objection": "No controls", "test": "Add controls"}
    http.return_value.getresponse.side_effect = [
        reply(json.dumps(item), usage={"prompt_tokens": 34, "completion_tokens": 7})
        for item in (cards, vote, vote, vote)
    ]
    assert main(["research", "--model", "proposer", "--brief", str(brief), "--directory", str(tmp_path / "s"),
                 "--judge-model", "a", "--judge-model", "b", "--judge-model", "c"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "rejected"
    assert result["usage"] == {"requests": 4, "reported_requests": 4,
                               "prompt_tokens": 136, "completion_tokens": 28}


def test_agenda_excerpt_key_reconstructs_only_its_own_source(http):
    driver = ChatDriver(base_url=LOCAL, model="test")
    payload = {"instructions": "Propose", "sources": {
        "study1": {"text": "A repeated claim."}, "study2": {"text": "A repeated claim."},
    }}
    http.return_value.getresponse.return_value = reply('{"cards":[{"quote":"@2.1"}]}')
    assert driver.respond("agenda", payload) == {
        "cards": [{"quote": "A repeated claim.", "source_ids": ["study2"]}]}
    http.return_value.getresponse.return_value = reply('{"cards":[{"quote":"@2.2"}]}')
    with pytest.raises(ValueError, match="Unknown source excerpt"):
        driver.respond("agenda", payload)


def test_independent_proposal_lists_only_its_assigned_quote_keys():
    payload = dict(primary_source="b", independent_proposal=True, sources={
        "a": {"text": "Other work."}, "b": {"text": "First observation. Second observation."}})
    system, request, _ = ChatDriver.prepare("agenda", payload)
    assert system.endswith("@2.1, @2.2")
    assert "@1.1" in request["payload"]["sources"]["a"]["text"]


def test_chat_design_supports_a_single_evaluator_for_disjoint_seed_sets(http):
    driver = ChatDriver(base_url=LOCAL, model="test")
    files = {"search_evaluator": "metric = measure()", "final_evaluator": "@same_as_search"}
    response = {"experiments": [{"sources": files, "task": {"final_evaluator": "final_evaluator.py"}}]}
    http.return_value.getresponse.return_value = reply(json.dumps(response))
    experiment = driver.respond("design", {})["experiments"][0]
    assert experiment["task"]["final_evaluator"] == "final_evaluator.py"
    assert experiment["sources"]["final_evaluator"] == files["search_evaluator"]


def test_cycle_budget_is_derived_only_for_the_short_form():
    task = {"search_seeds": [1, 2], "final_seeds": [3, 4, 5], "budget": {"cycles": 2}}
    llm._derive_budget(task)
    assert task["budget"] == {"cycles": 2, "agent_calls": 6, "search_evaluations": 6, "final_evaluations": 6}
    task["budget"]["search_evaluations"] = 1
    llm._derive_budget(task)
    assert task["budget"]["search_evaluations"] == 1


@pytest.mark.parametrize("explicit", [None, 4, -1])
def test_chat_defaults_only_absent_design_timeout(http, explicit):
    task = {} if explicit is None else {"timeout_seconds": explicit}
    http.return_value.getresponse.return_value = reply(json.dumps({"experiments": [{"task": task}]}))
    result = ChatDriver(base_url=LOCAL, model="test").respond("design", {})
    assert result["experiments"][0]["task"]["timeout_seconds"] == (10 if explicit is None else explicit)
