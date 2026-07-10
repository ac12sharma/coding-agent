"""Structured trace of an agent run: per-LLM-call tokens, latency, cost, and tool calls.

This is the observability substrate the eval harness (Phase 2) and the React dashboard (Phase 4)
build on, so it is JSON-serializable and carries totals.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class LLMCallRecord:
    step: int
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    tool_calls: list[str]
    cost_usd: float = 0.0
    recovered_calls: int = 0  # tool calls lifted from the text channel by the tolerant parser
    text: str = ""  # response text (truncated) — without this, traces can't be diagnosed


@dataclass
class Trace:
    task_id: str
    model: str
    prompt_version: str
    calls: list[LLMCallRecord] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    solved: bool = False
    stop_reason: str = ""
    steps: int = 0

    def add_call(self, rec: LLMCallRecord) -> None:
        self.calls.append(rec)

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt_tokens for c in self.calls)

    @property
    def completion_tokens(self) -> int:
        return sum(c.completion_tokens for c in self.calls)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def cost_usd(self) -> float:
        return sum(c.cost_usd for c in self.calls)

    @property
    def tool_call_count(self) -> int:
        return sum(len(c.tool_calls) for c in self.calls)

    @property
    def recovered_call_count(self) -> int:
        return sum(c.recovered_calls for c in self.calls)

    @property
    def wall_time_s(self) -> float:
        return (self.finished_at or time.time()) - self.started_at

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "solved": self.solved,
            "stop_reason": self.stop_reason,
            "steps": self.steps,
            "totals": {
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "total_tokens": self.total_tokens,
                "cost_usd": round(self.cost_usd, 6),
                "tool_calls": self.tool_call_count,
                "recovered_tool_calls": self.recovered_call_count,
                "wall_time_s": round(self.wall_time_s, 3),
            },
            "calls": [asdict(c) for c in self.calls],
        }

    def save(self, path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2) + "\n")
