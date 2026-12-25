"""Model providers behind one call: complete(system, user, schema) -> the reply as text."""

from __future__ import annotations

import os
from typing import Protocol

from .vocabulary import Vocabulary

MAX_TOKENS = 4000


class ModelError(RuntimeError):
    """The model gave no usable reply. The message is for the log, never for a customer."""


class LLM(Protocol):
    name: str

    def complete(self, system: str, user: str, schema: dict) -> str: ...


class AnthropicLLM:
    def __init__(self, model: str) -> None:
        import anthropic

        self.name = f"anthropic:{model}"
        self._model = model
        self._errors = anthropic.AnthropicError
        self._client = anthropic.Anthropic(timeout=45.0, max_retries=2)

    def complete(self, system: str, user: str, schema: dict) -> str:
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
        except self._errors as error:
            raise ModelError(type(error).__name__) from error
        if message.stop_reason != "end_turn":  # cut off, refused, or the schema could not be met
            raise ModelError(f"stopped early: {message.stop_reason}")
        return "".join(b.text for b in message.content if b.type == "text")


class OpenAILLM:
    def __init__(self, model: str) -> None:
        import openai

        self.name = f"openai:{model}"
        self._model = model
        self._errors = openai.OpenAIError
        self._client = openai.OpenAI(timeout=45.0, max_retries=2)

    def complete(self, system: str, user: str, schema: dict) -> str:
        try:
            response = self._client.responses.create(
                model=self._model,
                instructions=system,
                input=user,
                max_output_tokens=MAX_TOKENS,
                store=False,
                text={"format": {"type": "json_schema", "name": "reply", "strict": True, "schema": schema}},
            )
        except self._errors as error:
            raise ModelError(type(error).__name__) from error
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
