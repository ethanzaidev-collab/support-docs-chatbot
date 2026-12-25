"""Model providers behind one call: complete(system, user, schema) -> the reply as text."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any, Protocol

from .vocabulary import Vocabulary

MAX_TOKENS = 4000
CALL_SECONDS = 20.0  # for one reply. A customer is waiting, and an offer to pass the question on is better than a long silence
TRY_AGAIN_WITHIN = 5.0  # a call that failed at once gets a second one, a call that took its time does not
PAUSE = 1.0


class ModelError(RuntimeError):
    """The model gave no usable reply. The message is for the log, never for a customer."""


def _patiently(sdk, ask: Callable[[], Any]) -> Any:
    """One call, and a second one if the service was only busy or unreachable for a moment. The SDKs would
    also repeat a call that ran out of time, and the customer would wait for each of them."""
    base = getattr(sdk, "AnthropicError", None) or sdk.OpenAIError
    started = time.monotonic()
    for last in (False, True):
        try:
            return ask()
        except base as error:
            passing = isinstance(error, sdk.APIConnectionError) or getattr(error, "status_code", 0) in (408, 409, 429, *range(500, 600))
            slow = isinstance(error, sdk.APITimeoutError) or time.monotonic() - started > TRY_AGAIN_WITHIN
            if last or slow or not passing:
                raise ModelError(type(error).__name__) from error
        time.sleep(PAUSE)


class LLM(Protocol):
    name: str

    def complete(self, system: str, user: str, schema: dict) -> str: ...


class AnthropicLLM:
    def __init__(self, model: str) -> None:
        import anthropic

        self.name = f"anthropic:{model}"
        self._model = model
        self._sdk = anthropic
        self._client = anthropic.Anthropic(timeout=CALL_SECONDS, max_retries=0)

    def complete(self, system: str, user: str, schema: dict) -> str:
        message = _patiently(
            self._sdk,
            lambda: self._client.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            ),
        )
        if message.stop_reason != "end_turn":  # cut off, refused, or the schema could not be met
            raise ModelError(f"stopped early: {message.stop_reason}")
        return "".join(b.text for b in message.content if b.type == "text")


class OpenAILLM:
    def __init__(self, model: str) -> None:
        import openai

        self.name = f"openai:{model}"
        self._model = model
        self._sdk = openai
        self._client = openai.OpenAI(timeout=CALL_SECONDS, max_retries=0)

    def complete(self, system: str, user: str, schema: dict) -> str:
        response = _patiently(
            self._sdk,
            lambda: self._client.responses.create(
                model=self._model,
                instructions=system,
                input=user,
                max_output_tokens=MAX_TOKENS,
                store=False,
                text={"format": {"type": "json_schema", "name": "reply", "strict": True, "schema": schema}},
            ),
        )
        if response.status != "completed" or not response.output_text:
            raise ModelError(f"no usable reply: {response.status}")
        return response.output_text


def make_llm(provider: str, anthropic_model: str, openai_model: str, vocabulary: Vocabulary | None = None) -> LLM:
    """An explicit provider, else the one whose key is set, else the offline stand-in."""
    from .offline import OfflineLLM

    if not provider:
        if os.environ.get("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        elif os.environ.get("OPENAI_API_KEY"):
            provider = "openai"
        else:
            provider = "offline"
    if provider == "anthropic":
        return AnthropicLLM(anthropic_model)
    if provider == "openai":
        if not openai_model:
            raise ValueError("Set OPENAI_MODEL to the model you want to use")
        return OpenAILLM(openai_model)
    if provider == "offline":
        return OfflineLLM(vocabulary)
    raise ValueError(f"LLM_PROVIDER must be anthropic, openai or offline, not {provider!r}")
