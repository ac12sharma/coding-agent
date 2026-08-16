"""Worker: lease an attempt, run it (agent loop), heartbeat the lease while working, ack the
result. Killing a worker mid-attempt (no more heartbeats) lets the lease expire; the
controller's reaper requeues the attempt for a healthy worker — that's the recovery story.

CODEAGENT_WORKER_DELAY (seconds) is a test/demo hook: sleep before executing each attempt so
a kill can be timed deterministically.
"""

from __future__ import annotations

import os
import threading
import time

from codeagent.config import Config

_inference_gate: threading.BoundedSemaphore | None = None


def _gate(cfg: Config) -> threading.BoundedSemaphore:
    """Process-wide inference semaphore. Local backend: worker threads share one process, so
    this caps concurrent LLM calls at cfg.inference_concurrency (one small GPU/CPU model).
    Redis backend: each worker process runs one attempt at a time, so pool size *is* the
    inference concurrency — this gate is then per-process and effectively a no-op."""
    global _inference_gate
    if _inference_gate is None:
        _inference_gate = threading.BoundedSemaphore(cfg.inference_concurrency)
    return _inference_gate


class GatedClient:
    """Wrap an LLMClient so each complete() holds the inference semaphore — test runs and
    repo work stay parallel across attempts; only model calls contend."""

    def __init__(self, inner, sem):
        self.inner = inner
        self.sem = sem
        self.model = inner.model

    def complete(self, *args, **kwargs):
        with self.sem:
            return self.inner.complete(*args, **kwargs)


def execute_attempt(payload: dict, cfg: Config, worker_id: str) -> dict:
    """Run one attempt to completion and shape the result record."""
    from codeagent.agent.loop import Agent
    from codeagent.agent.task import demo_solution_script, demo_task
    from codeagent.models.llm import MockClient, get_client
    from codeagent.sandbox.runner import get_runner

    start = time.monotonic()
    base = {
        "aid": payload["aid"],
        "unit_id": payload["unit_id"],
        "attempt_idx": payload["attempt_idx"],
        "worker_id": worker_id,
    }
    try:
        retriever = None
        if payload["kind"] == "demo":
            task = demo_task()
            runner = get_runner(payload.get("runner", "local"), cfg)
        elif payload["kind"] == "instance":
            from codeagent.agent.instance import prepare_instance_task

            task, retriever = prepare_instance_task(payload["unit_id"], cfg)
            runner = get_runner("docker", cfg)
        else:
            raise ValueError(f"unknown attempt kind {payload['kind']!r}")
        client = (
            MockClient(demo_solution_script())
            if payload["client"] == "mock"
            else GatedClient(get_client(cfg), _gate(cfg))
        )

        def step_log(m):
            return print(f"[{worker_id}] {payload['aid']} {m}", flush=True)

        agent = Agent(
            client,
            cfg,
            runner=runner,
            retriever=retriever,
            temperature=payload.get("temperature", 0.0),
            log=step_log,
        )
        result = agent.solve(task)
        t = result.trace
        return {
            **base,
            "status": "done",
            "solved": result.solved,
            "stop_reason": result.stop_reason,
            "steps": t.steps,
            "patch": result.patch,
            "prompt_tokens": t.prompt_tokens,
            "completion_tokens": t.completion_tokens,
            "total_tokens": t.total_tokens,
            "cost_usd": t.cost_usd,
            "recovered_tool_calls": t.recovered_call_count,
            "wall_time_s": round(time.monotonic() - start, 1),
        }
    except Exception as e:  # attempt failure is a result, not a worker crash
        return {
            **base,
            "status": "error",
            "solved": False,
            "error": f"{type(e).__name__}: {e}"[:300],
            "total_tokens": 0,
            "cost_usd": 0.0,
            "wall_time_s": round(time.monotonic() - start, 1),
        }


class Worker:
    def __init__(
        self, queue, worker_id: str, cfg: Config | None = None, executor=execute_attempt, log=print
    ):
        self.q = queue
        self.worker_id = worker_id
        self.cfg = cfg or Config.load()
        self.executor = executor
        self.log = log
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def _heartbeat_loop(self, aid: str, done: threading.Event) -> None:
        while not done.wait(self.cfg.heartbeat_sec):
            self.q.heartbeat(aid)

    def run_one(self, payload: dict) -> None:
        aid = payload["aid"]
        if self.q.is_cancelled(payload["unit_id"]):
            self.q.ack(
                aid,
                {
                    "aid": aid,
                    "unit_id": payload["unit_id"],
                    "attempt_idx": payload["attempt_idx"],
                    "worker_id": self.worker_id,
                    "status": "cancelled",
                    "solved": False,
                    "total_tokens": 0,
                    "cost_usd": 0.0,
                    "wall_time_s": 0.0,
                },
            )
            self.log(f"[{self.worker_id}] {aid} cancelled (budget)")
            return
        done = threading.Event()
        hb = threading.Thread(target=self._heartbeat_loop, args=(aid, done), daemon=True)
        hb.start()  # heartbeats cover the whole attempt — a slow worker is alive, not dead
        try:
            delay = float(os.environ.get("CODEAGENT_WORKER_DELAY", "0") or 0)
            if delay:
                time.sleep(delay)  # demo/test hook: widens the kill window
            result = self.executor(payload, self.cfg, self.worker_id)
        finally:
            done.set()
        self.q.ack(aid, result)
        self.log(f"[{self.worker_id}] {aid} {result['status']} solved={result.get('solved')}")

    def run_forever(self) -> None:
        self.log(f"[{self.worker_id}] worker up (lease_ttl={self.cfg.lease_ttl_sec}s)")
        while not self._stop.is_set():
            payload = self.q.lease(self.worker_id, block_sec=2.0)
            if payload is not None:
                self.run_one(payload)
