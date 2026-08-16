"""The pluggable LLM interface and its implementations.

`LLMClient` is the seam the whole agent talks to. `OllamaClient` is the local, $0 default;
`MockClient` scripts responses for tests/demos. A frontier client (Anthropic) is a drop-in for
the same protocol — wired when a comparison run is wanted.
"""

from __future__ import annotations

import ast
import json
import re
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
    recovered: bool = False  # True if lifted out of the text channel by the tolerant parser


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

    def complete(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> LLMResponse: ...


_FENCE_RE = re.compile(r"```[a-zA-Z]*\n(.*?)```", re.DOTALL)
_TOOL_CALL_TAG_RE = re.compile(r"<tool_call>(.*?)</tool_call>", re.DOTALL)


def _json_candidates(text: str) -> list[str]:
    """Candidate JSON snippets in priority order: <tool_call> tags, code fences, then
    brace-balanced objects found in the raw text (first few start positions only)."""
    cands = [m.group(1).strip() for m in _TOOL_CALL_TAG_RE.finditer(text)]
    cands += [m.group(1).strip() for m in _FENCE_RE.finditer(text)]
    starts = [i for i, ch in enumerate(text) if ch == "{"][:5]
    for start in starts:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif in_str:
                in_str = ch != '"'
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    cands.append(text[start : i + 1])
                    break
    return cands


def _loads_lenient(snippet: str) -> Any | None:
    try:
        return json.loads(snippet)
    except json.JSONDecodeError:
        pass
    try:  # single quotes / True / None — python-literal style
        return ast.literal_eval(snippet)
    except (ValueError, SyntaxError):
        return None


_NAME_KEYS = ("name", "tool", "tool_name")
_ARG_KEYS = ("arguments", "parameters", "args", "input")


def _as_tool_call(obj: Any, valid_names: set[str]) -> ToolCall | None:
    if not isinstance(obj, dict):
        return None
    low = {str(k).lower(): v for k, v in obj.items()}
    if isinstance(low.get("function"), dict):  # OpenAI-style nesting
        return _as_tool_call(low["function"], valid_names)
    name = next((low[k] for k in _NAME_KEYS if isinstance(low.get(k), str)), None)
    if name is None or name not in valid_names:
        return None  # principled filter: only recover calls to tools we actually advertised
    args = next((low[k] for k in _ARG_KEYS if k in low), {})
    if isinstance(args, str):
        args = _loads_lenient(args) or {}
    if not isinstance(args, dict):
        args = {}
    return ToolCall(name=name, arguments=args, recovered=True)


def recover_tool_calls(text: str, valid_names: set[str]) -> list[ToolCall]:
    """Recover the first genuine near-miss tool call from the text channel.

    Small local models often emit a well-formed call as plain (or fenced) JSON text instead
    of the structured tool_calls field. Recovery only accepts objects that name an advertised
    tool — it does not invent intent from prose.
    """
    if not text or not valid_names:
        return []
    for snippet in _json_candidates(text):
        call = _as_tool_call(_loads_lenient(snippet), valid_names)
        if call:
            return [call]
    return []


def tool_names(tools: list[dict] | None) -> set[str]:
    names = set()
    for t in tools or []:
        name = (t.get("function") or {}).get("name")
        if name:
            names.add(name)
    return names


def parse_ollama_response(
    data: dict, latency_ms: float, model: str, valid_names: set[str] | None = None
) -> LLMResponse:
    """Map an Ollama /api/chat response to an LLMResponse (pure — unit-testable without HTTP).

    If the structured tool_calls field is empty and valid_names is given, fall back to
    recovering a near-miss call from the text channel (see recover_tool_calls).
    """
    msg = data.get("message") or {}
    text = msg.get("content", "") or ""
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
    if not tool_calls and valid_names:
        tool_calls = recover_tool_calls(text, valid_names)
    return LLMResponse(
        text=text,
        tool_calls=tool_calls,
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
        completion_tokens=int(data.get("eval_count") or 0),
        latency_ms=latency_ms,
        model=model,
    )


class OllamaClient:
    """Local model via Ollama's /api/chat. httpx is imported lazily so the rest of the package
    (and the tests/mock demo) run without it installed."""

    def __init__(
        self, config: Config | None = None, model: str | None = None, base_url: str | None = None
    ):
        cfg = config or Config.load(dotenv=None)
        try:
            import httpx
        except ImportError as e:
            raise OllamaError(
                "httpx is required for the Ollama client — run `pip install -e .` (httpx is a "
                "dependency) or `make dev`."
            ) from e
        self._httpx = httpx
        self.model = model or cfg.agent_model
        self.base_url = (base_url or cfg.ollama_base_url).rstrip("/")
        self._client = httpx.Client(timeout=float(cfg.per_attempt_timeout_sec))

    def complete(self, messages, tools=None, *, temperature=0.0, max_tokens=2048):
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            # long keep_alive: on small-RAM machines the default 5m evicts the model between
            # attempts, and a cold reload under memory pressure can take minutes
            "keep_alive": "30m",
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
                "`ollama serve` and pull the model."
            ) from e
        except self._httpx.HTTPStatusError as e:
            raise OllamaError(
                f"Ollama returned {e.response.status_code}: {e.response.text[:300]}"
            ) from e
        latency_ms = (time.monotonic() - start) * 1000
        return parse_ollama_response(r.json(), latency_ms, self.model, tool_names(tools))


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
            "when we do a frontier comparison run. Use CODEAGENT_LLM_PROVIDER=ollama for now."
        )
    raise ValueError(f"unknown llm_provider {cfg.llm_provider!r}")
