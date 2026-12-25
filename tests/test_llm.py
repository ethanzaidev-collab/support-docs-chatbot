"""The two real providers, checked against the installed SDKs without calling anyone.

These tests show that the requests fit the SDKs' own signatures and that every way a reply can end is
handled. They do not show that a real account works; that is a live check, not a test."""

from __future__ import annotations

import inspect
from types import SimpleNamespace as Thing

import pytest

from supportbot.llm import AnthropicLLM, ModelError, OpenAILLM, make_llm
from supportbot.prompts import ANSWER_SCHEMA, REWRITE_SCHEMA


def fake(real, reply):
    """A stand-in for an SDK method that refuses arguments the real one does not have."""
    signature = inspect.signature(real)

    def call(**arguments):
        signature.bind(**arguments)
        call.sent = arguments
        if isinstance(reply, Exception):
            raise reply
        return reply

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
