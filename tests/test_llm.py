"""The two real providers, checked against the installed SDKs without calling anyone.

These tests show that the requests fit the SDKs' own signatures and that every way a reply can end is
handled. They do not show that a real account works; that is a live check, not a test."""

from __future__ import annotations

import inspect
import socket
import time
from types import SimpleNamespace as Thing

import httpx
import pytest

import supportbot.llm as llm_module
from supportbot.llm import AnthropicLLM, ModelError, OpenAILLM, make_llm
from supportbot.prompts import ANSWER_SCHEMA, REWRITE_SCHEMA


def fake(real, reply):
    """A stand-in for an SDK method that refuses arguments the real one does not have. A list is one reply for each call."""
    signature = inspect.signature(real)

    def call(**arguments):
        signature.bind(**arguments)
        call.sent = arguments
        call.times += 1
        now = reply.pop(0) if isinstance(reply, list) else reply
        if isinstance(now, Exception):
            raise now
        return now

    call.times = 0
    return call


@pytest.fixture
def claude(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    llm = AnthropicLLM("claude-sonnet-5-6")

    def answer(reply):
        llm._client = Thing(messages=Thing(create=fake(llm.__class__("x")._client.messages.create, reply)))
        return llm

    return answer


@pytest.fixture
def gpt(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    llm = OpenAILLM("some-model")

    def answer(reply):
        llm._client = Thing(responses=Thing(create=fake(llm.__class__("x")._client.responses.create, reply)))
        return llm

    return answer


def test_claude(claude):
    llm = claude(Thing(stop_reason="end_turn", content=[Thing(type="thinking"), Thing(type="text", text='{"a": 1}')]))
    assert llm.complete("system", "user", ANSWER_SCHEMA) == '{"a": 1}'
    sent = llm._client.messages.create.sent
    assert sent["output_config"]["format"] == {"type": "json_schema", "schema": ANSWER_SCHEMA} and sent["system"] == "system"


@pytest.mark.parametrize("reason", ["max_tokens", "refusal", "something_new", None])
def test_claude_stopping_early_is_an_error(claude, reason):
    with pytest.raises(ModelError):
        claude(Thing(stop_reason=reason, content=[Thing(type="text", text='{"a"')])).complete("s", "u", ANSWER_SCHEMA)


def test_gpt(gpt):
    llm = gpt(Thing(status="completed", output_text='{"a": 1}'))
    assert llm.complete("system", "user", REWRITE_SCHEMA) == '{"a": 1}'
    sent = llm._client.responses.create.sent
    assert sent["text"]["format"]["strict"] is True and sent["store"] is False


@pytest.mark.parametrize("status, text", [("incomplete", '{"a"'), ("completed", ""), ("failed", "")])
def test_gpt_stopping_early_is_an_error(gpt, status, text):
    with pytest.raises(ModelError):
        gpt(Thing(status=status, output_text=text)).complete("s", "u", REWRITE_SCHEMA)


def test_sdk_errors_do_not_escape_or_carry_their_text(claude, gpt):
    import anthropic
    import openai

    for llm, error in ((claude, anthropic.AnthropicError("key sk-123 is wrong")), (gpt, openai.OpenAIError("key sk-123 is wrong"))):
        with pytest.raises(ModelError) as caught:
            llm(error).complete("s", "u", ANSWER_SCHEMA)
        assert "sk-123" not in str(caught.value)


def failures(sdk) -> dict:
    request = httpx.Request("POST", "https://api.example/")

    def status(code: int, kind) -> Exception:
        return kind("text", response=httpx.Response(code, request=request), body=None)

    return {
        "slow": sdk.APITimeoutError(request=request),
        "unreachable": sdk.APIConnectionError(request=request),
        "busy": status(429, sdk.RateLimitError),
        "broken": status(529, sdk.InternalServerError),
        "wrong key": status(401, sdk.AuthenticationError),
    }


@pytest.mark.parametrize("why, calls", [("slow", 1), ("unreachable", 2), ("busy", 2), ("broken", 2), ("wrong key", 1)])
def test_a_second_call_only_after_a_failure_that_may_pass(claude, gpt, monkeypatch, why, calls):
    """And not after one that ran out of time: the customer has waited for that already."""
    import anthropic
    import openai

    monkeypatch.setattr(llm_module, "PAUSE", 0)
    good = {
        claude: Thing(stop_reason="end_turn", content=[Thing(type="text", text="{}")]),
        gpt: Thing(status="completed", output_text="{}"),
    }
    for make, sdk, method in ((claude, anthropic, ("messages", "create")), (gpt, openai, ("responses", "create"))):
        llm = make([failures(sdk)[why], good[make]])
        call = getattr(getattr(llm._client, method[0]), method[1])
        if calls == 2:
            assert llm.complete("s", "u", ANSWER_SCHEMA) == "{}"
        else:
            with pytest.raises(ModelError):
                llm.complete("s", "u", ANSWER_SCHEMA)
        assert call.times == calls
        twice = make([failures(sdk)[why]] * 3)
        with pytest.raises(ModelError):
            twice.complete("s", "u", ANSWER_SCHEMA)
        assert getattr(getattr(twice._client, method[0]), method[1]).times == calls


def test_a_model_that_never_answers_is_given_up(monkeypatch):
    """The real SDKs, against a server on this computer that takes the question and stays silent."""
    monkeypatch.setattr(llm_module, "CALL_SECONDS", 0.4)
    with socket.create_server(("127.0.0.1", 0)) as silent:
        for name in ("ANTHROPIC", "OPENAI"):
            monkeypatch.setenv(f"{name}_API_KEY", "not-a-real-key")
            monkeypatch.setenv(f"{name}_BASE_URL", f"http://127.0.0.1:{silent.getsockname()[1]}")
        for llm in (AnthropicLLM("a"), OpenAILLM("b")):
            started = time.monotonic()
            with pytest.raises(ModelError, match="APITimeoutError"):
                llm.complete("s", "u", ANSWER_SCHEMA)
            assert time.monotonic() - started < 2


@pytest.mark.parametrize("schema", [ANSWER_SCHEMA, REWRITE_SCHEMA])
def test_schemas_fit_strict_mode(schema):
    """Strict mode wants every property listed as required and no extra ones, on every level."""

    def walk(node):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
            [walk(p) for p in node["properties"].values()]
        if node.get("type") == "array":
            walk(node["items"])

    walk(schema)


def test_choosing_a_provider(monkeypatch):
    assert make_llm("", "a", "").name == "offline"
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    with pytest.raises(ValueError, match="OPENAI_MODEL"):
        make_llm("", "a", "")
    assert make_llm("", "a", "m").name == "openai:m"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert make_llm("", "a", "m").name == "anthropic:a"
    assert make_llm("offline", "a", "m").name == "offline"
    with pytest.raises(ValueError):
        make_llm("chatgpt", "a", "m")
