"""Local backend: MemoryQueue + worker threads in one process. Same queue semantics, same
controller code path as the Redis backend — swap is a --backend flag."""

from __future__ import annotations

import threading

from codeagent.config import Config
from codeagent.orchestrator.controller import OrchestratorRun, run_best_of_n
from codeagent.orchestrator.queue import MemoryQueue
from codeagent.orchestrator.worker import Worker, execute_attempt


def run_local(units: list[str], *, n: int, kind: str, client: str, workers: int = 2,
              cfg: Config | None = None, executor=execute_attempt, log=print,
              timeout_sec: float | None = None) -> OrchestratorRun:
    cfg = cfg or Config.load()
    queue = MemoryQueue(lease_ttl_sec=cfg.lease_ttl_sec, max_retries=cfg.max_attempt_retries)
    pool = [Worker(queue, f"local-{i}", cfg, executor=executor, log=log)
            for i in range(workers)]
    threads = [threading.Thread(target=w.run_forever, daemon=True) for w in pool]
    for t in threads:
        t.start()
    try:
        return run_best_of_n(queue, units, n=n, kind=kind, client=client, cfg=cfg,
                             log=log, timeout_sec=timeout_sec)
    finally:
        for w in pool:
            w.stop()
