"""The pluggable LLM interface and its implementations.

`LLMClient` is the seam the whole agent talks to. `OllamaClient` is the local, $0 default;
`MockClient` scripts responses for tests/demos. A frontier client (Anthropic) is a drop-in for
the same protocol — wired when a comparison run is wanted.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

from codeagent.config import Config


class OllamaError(RuntimeError):
    pass


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    id: str | None = None


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    model: str

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMClient(Protocol):
    model: str

    def complete(self, messages: list[dict], tools: list[dict] | None = None, *,
                 temperature: float = 0.0, max_tokens: int = 2048) -> LLMResponse: ...


def parse_ollama_response(data: dict, latency_ms: float, model: str) -> LLMResponse:
    """Map an Ollama /api/chat response to an LLMResponse (pure — unit-testable without HTTP)."""
    msg = data.get("message") or {}
    tool_calls: list[ToolCall] = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        args = fn.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"_raw": args}
        tool_calls.append(ToolCall(name=fn.get("name", ""), arguments=args or {}))
    return LLMResponse(
        text=msg.get("content", "") or "",
        tool_calls=tool_calls,
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
        completion_tokens=int(data.get("eval_count") or 0),
        latency_ms=latency_ms,
        model=model,
    )


class OllamaClient:
    """Local model via Ollama's /api/chat. httpx is imported lazily so the rest of the package
    (and the tests/mock demo) run without it installed."""

    def __init__(self, config: Config | None = None, model: str | None = None,
                 base_url: str | None = None):
        cfg = config or Config.load(dotenv=None)
        try:
            import httpx
        except ImportError as e:
            raise OllamaError(
                "httpx is required for the Ollama client — run `pip install -e .` (httpx is a "
                "dependency) or `make dev`.") from e
        self._httpx = httpx
        self.model = model or cfg.agent_model
        self.base_url = (base_url or cfg.ollama_base_url).rstrip("/")
        self._client = httpx.Client(timeout=float(cfg.per_attempt_timeout_sec))

    def complete(self, messages, tools=None, *, temperature=0.0, max_tokens=2048):
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if tools:
            payload["tools"] = tools
        start = time.monotonic()
        try:
            r = self._client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
        except self._httpx.ConnectError as e:
            raise OllamaError(
                f"could not reach Ollama at {self.base_url} — is it running? Start it with "
                "`ollama serve` and pull the model.") from e
        except self._httpx.HTTPStatusError as e:
            raise OllamaError(f"Ollama returned {e.response.status_code}: {e.response.text[:300]}") from e
        latency_ms = (time.monotonic() - start) * 1000
        return parse_ollama_response(r.json(), latency_ms, self.model)


class MockClient:
    """Scripted client for tests/demos: returns queued responses regardless of input."""

    def __init__(self, script: list[LLMResponse], model: str = "mock"):
        self.model = model
        self._script = list(script)
        self.calls: list[list[dict]] = []

    def complete(self, messages, tools=None, *, temperature=0.0, max_tokens=2048):
        self.calls.append(messages)
        if self._script:
            return self._script.pop(0)
        return LLMResponse("(no more scripted responses)", [], 0, 0, 0.0, self.model)


def get_client(config: Config | None = None) -> LLMClient:
    cfg = config or Config.load()
    if cfg.llm_provider == "ollama":
        return OllamaClient(cfg)
    if cfg.llm_provider == "anthropic":
        raise NotImplementedError(
            "The Anthropic client is a drop-in for this same LLMClient interface — it gets wired "
            "when we do a frontier comparison run. Use CODEAGENT_LLM_PROVIDER=ollama for now.")
    raise ValueError(f"unknown llm_provider {cfg.llm_provider!r}")
