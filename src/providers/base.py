"""The contract every model provider implements."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

SYSTEM_PROMPT = "Follow the instructions exactly. Return only the requested answer, with no explanation."


@dataclass(frozen=True)
class ModelRequest:
    prompt: str
    max_output_tokens: int
    temperature: float
    seed: int
    timeout_s: float


@dataclass(frozen=True)
class ModelResponse:
    text: str
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str | None = None
    simulated: bool = False


class ProviderError(Exception):
    """The message is shown to users, so it must never contain raw provider payloads."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class ProviderTimeout(ProviderError):
    pass


class Adapter(Protocol):
    simulated: bool
    needs_warmup: bool

    def describe(self, model: str) -> dict[str, Any]:
        """Return identifying details, or raise ProviderError if the model is unavailable."""

    def generate(self, model: str, request: ModelRequest) -> ModelResponse: ...

    def release(self, model: str) -> None:
        """Free resources after a model's cases are finished. Must not raise."""


def max_input_tokens(prompt: str) -> int:
    """Upper bound: these tokenizers never produce more tokens than UTF-8 bytes, plus room for the chat template."""
    return len(prompt.encode("utf-8", "replace")) + len(SYSTEM_PROMPT) + 64
