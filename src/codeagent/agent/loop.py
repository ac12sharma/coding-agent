"""The single-agent control loop: retrieve (search/read) -> edit -> run tests -> iterate,
bounded by max_steps and a wall-clock timeout, emitting a full trace and a final patch."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from codeagent.agent.prompts import PROMPT_VERSION, SYSTEM_PROMPT, initial_user_message
from codeagent.agent.tools import TOOLS, ToolExecutor
from codeagent.agent.trace import LLMCallRecord, Trace
from codeagent.agent.workspace import Workspace
from codeagent.config import Config
from codeagent.models.llm import LLMClient
from codeagent.models.pricing import cost_usd
from codeagent.sandbox.runner import get_runner


@dataclass
class AgentResult:
    task_id: str
    solved: bool
    patch: str
    trace: Trace
    stop_reason: str


class Agent:
    def __init__(self, client: LLMClient, config: Config | None = None, runner=None,
                 log: Callable[[str], None] | None = None):
        self.client = client
        self.cfg = config or Config.load()
        self.runner = runner or get_runner(self.cfg.sandbox_runner, self.cfg)
        self._log = log or (lambda *_: None)

    def _assistant_msg(self, resp) -> dict:
        m: dict = {"role": "assistant", "content": resp.text or ""}
        if resp.tool_calls:
            m["tool_calls"] = [
                {"function": {"name": tc.name, "arguments": tc.arguments}} for tc in resp.tool_calls
            ]
        return m

    def solve(self, task) -> AgentResult:
        ws = Workspace.from_files(task.files) if task.files else Workspace(Path(task.repo_dir))
        executor = ToolExecutor(ws, self.runner, task)
        trace = Trace(task_id=task.task_id, model=self.client.model, prompt_version=PROMPT_VERSION)
        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": initial_user_message(task)},
        ]
        solved = False
        stop = "max_steps"
        start = time.monotonic()
        try:
            for step in range(1, self.cfg.max_steps + 1):
                trace.steps = step
                resp = self.client.complete(
                    messages, TOOLS, temperature=0.0, max_tokens=self.cfg.max_tokens)
                trace.add_call(LLMCallRecord(
                    step=step, model=resp.model,
                    prompt_tokens=resp.prompt_tokens, completion_tokens=resp.completion_tokens,
                    latency_ms=resp.latency_ms,
                    tool_calls=[tc.name for tc in resp.tool_calls],
                    cost_usd=cost_usd(resp.model, resp.prompt_tokens, resp.completion_tokens)))
                self._log(f"step {step}: {', '.join(tc.name for tc in resp.tool_calls) or '(no tool)'}")
                messages.append(self._assistant_msg(resp))

                if not resp.tool_calls:
                    messages.append({"role": "user",
                                     "content": "Use a tool, or call finish when tests pass."})
                    if time.monotonic() - start > self.cfg.per_attempt_timeout_sec:
                        stop = "timeout"
                        break
                    continue

                finished = False
                for tc in resp.tool_calls:
                    result = executor.execute(tc)
                    messages.append({"role": "tool", "content": result.content, "tool_name": tc.name})
                    if result.test_summary is not None and result.test_summary.ok:
                        solved = True
                    finished = finished or result.finished

                if solved:
                    stop = "tests_passed"
                    break
                if finished:
                    stop = "finished"
                    break
                if time.monotonic() - start > self.cfg.per_attempt_timeout_sec:
                    stop = "timeout"
                    break

            patch = ws.diff()
            if not solved:
                # authoritative self-verification (never uses held-out eval tests)
                _, summary = self.runner.run_tests(repo_dir=ws.root, test_cmd=task.test_cmd)
                solved = summary.ok
            trace.solved = solved
            trace.stop_reason = stop
            trace.finished_at = time.time()
            self._log(f"done: solved={solved} stop={stop} steps={trace.steps}")
            return AgentResult(task.task_id, solved, patch, trace, stop)
        finally:
            if task.files:
                ws.cleanup()
