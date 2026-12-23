"""Real local models through Ollama's HTTP API (https://docs.ollama.com/api/chat)."""

from __future__ import annotations

import ipaddress
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from src.providers.base import SYSTEM_PROMPT, ModelRequest, ModelResponse, ProviderError, ProviderTimeout

CONTEXT_TOKENS = 8_192  # larger than the biggest allowed prompt plus reply, so prompts are never cut


def _local_url(url: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = False
    if parts.scheme != "http" or not local or parts.username or parts.path.strip("/") or parts.query:
        raise ValueError("The Ollama address must be on this computer, for example http://127.0.0.1:11434")
    return url.rstrip("/")


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class OllamaAdapter:
    simulated = False
    needs_warmup = True

    def __init__(self, base_url: str, allowed: list[str], transport: httpx.BaseTransport | None = None):
        self.allowed = allowed
        # trust_env=False keeps prompts away from any system-wide proxy.
        self._client = httpx.Client(base_url=_local_url(base_url), timeout=10, trust_env=False, transport=transport)

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderError("Could not connect to Ollama. Is the Ollama app open?", retryable=True) from exc
        except httpx.TimeoutException as exc:
            raise ProviderTimeout("No reply within the time limit") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Connection problem ({type(exc).__name__})") from exc
        if response.status_code == 404:
            raise ProviderError("Ollama does not have this model installed")
        if response.status_code != 200:
            raise ProviderError(f"Ollama returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderError("Ollama returned an unreadable reply") from exc
        if not isinstance(body, dict):
            raise ProviderError("Ollama returned an unexpected reply")
        return body

    def installed(self) -> dict[str, dict[str, Any]]:
        models = self._call("GET", "/api/tags").get("models") or []
        return {m["name"]: m for m in models if isinstance(m, dict) and isinstance(m.get("name"), str)}

    def available(self) -> list[str]:
        """Configured models that are also installed."""
        names = self.installed()
        return [m for m in self.allowed if m in names]

    def describe(self, model: str) -> dict[str, Any]:
        if model not in self.allowed:
            raise ProviderError(f"'{model}' is not in LAB_OLLAMA_MODELS")
        found = self.installed().get(model)
        if found is None:
            raise ProviderError(f"'{model}' is not installed in Ollama")
        details = found.get("details") or {}
        return {
            "provider": "ollama", "kind": "real local model", "digest": found.get("digest"),
            "parameter_size": details.get("parameter_size"), "quantization": details.get("quantization_level"),
            "ollama_version": self._call("GET", "/api/version").get("version"), "context_tokens": CONTEXT_TOKENS,
        }

    def generate(self, model: str, request: ModelRequest) -> ModelResponse:
        if model not in self.allowed:
            raise ProviderError(f"'{model}' is not in LAB_OLLAMA_MODELS")
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": request.prompt}],
            "stream": False,
            "keep_alive": "5m",
            "options": {"temperature": request.temperature, "seed": request.seed,
                        "num_predict": request.max_output_tokens, "num_ctx": CONTEXT_TOKENS},
        }
        start = time.monotonic()
        timeout = httpx.Timeout(request.timeout_s, connect=min(5, request.timeout_s))
        body = self._call("POST", "/api/chat", json=payload, timeout=timeout)
        latency_ms = (time.monotonic() - start) * 1000
        message = body.get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str):
            raise ProviderError("Ollama's reply had no text")
        reason = body.get("done_reason")
        return ModelResponse(text=text, latency_ms=latency_ms, input_tokens=_count(body.get("prompt_eval_count")),
                             output_tokens=_count(body.get("eval_count")),
                             finish_reason=reason if isinstance(reason, str) else None)

    def release(self, model: str) -> None:
        try:
            self._call("POST", "/api/generate", json={"model": model, "keep_alive": 0})
        except ProviderError:
            pass
