"""Provider-independent LLM client.

Providers (``LLM_PROVIDERS``, tried in order, so the list is also the fallback order):

* ``ollama``: a local model through Ollama's HTTP API. Free; the default suggestion for
  development (``qwen2.5:1.5b`` runs on an 8 GB laptop without a GPU).
* ``openai_compatible``: any server that speaks the OpenAI chat-completions protocol:
  OpenAI itself, Azure OpenAI (set ``OPENAI_API_KEY_HEADER=api-key`` and
  ``OPENAI_API_VERSION``), vLLM, LM Studio, llama.cpp server and others.

Every call has a timeout, a bounded number of retries, a JSON schema for the reply when one is
asked for, and returns token counts and latency. Credentials come only from the environment.

Answers are not streamed to the patient: an information answer must pass the grounding
validator (every claim cited) before any of it is shown, so it is checked whole.

The standard library is used for HTTP, so no extra dependency is needed.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import Settings, get_settings


class LLMError(Exception):
    """Every configured provider failed (or none is configured)."""


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    attempts: list[str] = field(default_factory=list)

    def json(self) -> Any:
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise LLMError("the model did not return valid JSON") from exc


class Provider(Protocol):
    name: str
    model: str

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> LLMResponse: ...


def _post_json(
    url: str, body: dict[str, Any], headers: dict[str, str], timeout: float
) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        raise LLMError("provider URLs must use http or https")
    req = urllib.request.Request(  # noqa: S310 - scheme checked above
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - configured URL
            data: dict[str, Any] = json.loads(resp.read().decode())
            return data
    except urllib.error.HTTPError as exc:
        raise LLMError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"connection failed: {type(exc).__name__}") from None
    except json.JSONDecodeError:
        raise LLMError("the provider returned invalid JSON") from None


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float) -> None:
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"num_predict": max_tokens, "temperature": 0},
        }
        if schema is not None:
            body["format"] = schema
        data = _post_json(f"{self.base_url}/api/chat", body, {}, self.timeout)
        text = str((data.get("message") or {}).get("content") or "")
        return LLMResponse(
            text=text,
            provider=self.name,
            model=str(data.get("model") or self.model),
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
        )


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout: float,
        key_header: str = "Authorization",
        api_version: str | None = None,
    ) -> None:
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout
        self.api_key, self.key_header, self.api_version = api_key, key_header, api_version

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0,
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": schema, "strict": True},
            }
        headers: dict[str, str] = {}
        if self.api_key:
            headers[self.key_header] = (
                f"Bearer {self.api_key}"
                if self.key_header.lower() == "authorization"
                else self.api_key
            )
        url = f"{self.base_url}/chat/completions"
        if self.api_version:
            url += f"?api-version={self.api_version}"
        data = _post_json(url, body, headers, self.timeout)
        try:
            text = str(data["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError):
            raise LLMError("unexpected reply shape") from None
        usage = data.get("usage") or {}
        return LLMResponse(
            text=text,
            provider=self.name,
            model=str(data.get("model") or self.model),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


class LLMClient:
    """Tries each provider in order, each up to ``1 + retries`` times."""

    def __init__(self, providers: list[Provider], retries: int = 1, backoff: float = 0.5) -> None:
        self.providers, self.retries, self.backoff = providers, retries, backoff

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    @property
    def description(self) -> str:
        return ", ".join(f"{p.name}/{p.model}" for p in self.providers) or "none"

    def complete(
        self,
        system: str,
        user: str,
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 512,
    ) -> LLMResponse:
        if not self.providers:
            raise LLMError("no LLM provider is configured (LLM_PROVIDERS is empty)")
        attempts: list[str] = []
        for provider in self.providers:
            for attempt in range(self.retries + 1):
                started = time.perf_counter()
                try:
                    resp = provider.complete(system, user, schema=schema, max_tokens=max_tokens)
                except LLMError as exc:
                    attempts.append(f"{provider.name}: {exc}")
                    if attempt < self.retries:
                        time.sleep(self.backoff * (2**attempt))
                    continue
                if not resp.text.strip():
                    attempts.append(f"{provider.name}: empty reply")
                    continue
                resp.latency_ms = int((time.perf_counter() - started) * 1000)
                resp.attempts = attempts + [f"{provider.name}: ok"]
                return resp
        raise LLMError("all providers failed: " + "; ".join(attempts))


def build_client(settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    providers: list[Provider] = []
    for name in s.llm_providers:
        if name == "ollama":
            providers.append(
                OllamaProvider(s.ollama_base_url, s.ollama_model, s.llm_timeout_seconds)
            )
        elif name == "openai_compatible" and s.openai_base_url and s.openai_model:
            key = s.openai_api_key.get_secret_value() if s.openai_api_key else None
            providers.append(
                OpenAICompatibleProvider(
                    s.openai_base_url,
                    s.openai_model,
                    key,
                    s.llm_timeout_seconds,
                    s.openai_api_key_header,
                    s.openai_api_version,
                )
            )
    return LLMClient(providers, retries=s.llm_retries)
