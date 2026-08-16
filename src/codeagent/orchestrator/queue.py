"""The work queue: at-least-once delivery with leases, visibility-timeout requeue, and a
dead-letter list.

Semantics (identical across backends):
- `enqueue(payload)` — payload carries a unique attempt id (`aid`); attempts are idempotent by
  design: results are keyed by aid, so a rare double-execution overwrites the same key rather
  than double-counting.
- `lease(worker_id)` — atomically claim one attempt; a lease key with TTL marks liveness.
- `heartbeat(aid)` — refresh the lease TTL while the attempt runs.
- `ack(aid, result)` — store the result, release the claim.
- `requeue_expired()` — controller-side reaper: claimed attempts whose lease expired (worker
  died) go back to pending; after `max_retries` requeues they land in the dead-letter list.
- `cancel(unit_id)` / `is_cancelled(unit_id)` — budget enforcement: workers check the flag on
  lease and ack immediately with status "cancelled".

`RedisQueue` maps this onto Redis lists/keys (BLMOVE + SET EX). `MemoryQueue` mirrors the
exact semantics in-process (injectable clock) so the machinery is unit-testable without Redis.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Protocol

PREFIX = "caq"


class WorkQueue(Protocol):
    def enqueue(self, payload: dict) -> None: ...
    def lease(self, worker_id: str, block_sec: float = 2.0) -> dict | None: ...
    def heartbeat(self, aid: str) -> None: ...
    def ack(self, aid: str, result: dict) -> None: ...
    def get_result(self, aid: str) -> dict | None: ...
    def requeue_expired(self) -> list[str]: ...
    def cancel(self, unit_id: str) -> None: ...
    def is_cancelled(self, unit_id: str) -> bool: ...
    def dead_letters(self) -> list[str]: ...


class MemoryQueue:
    """In-process WorkQueue with identical semantics; `clock` injectable for tests."""

    def __init__(self, lease_ttl_sec: float = 60, max_retries: int = 2, clock=time.monotonic):
        self.lease_ttl = lease_ttl_sec
        self.max_retries = max_retries
        self.clock = clock
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._pending: list[str] = []
        self._tasks: dict[str, dict] = {}
        self._retries: dict[str, int] = {}
        self._processing: dict[str, float] = {}  # aid -> lease expiry
        self._results: dict[str, dict] = {}
        self._dead: list[str] = []
        self._cancelled: set[str] = set()

    def enqueue(self, payload):
        with self._cv:
            aid = payload["aid"]
            self._tasks[aid] = payload
            self._retries.setdefault(aid, 0)
            self._pending.append(aid)
            self._cv.notify()

    def lease(self, worker_id, block_sec=2.0):
        deadline = self.clock() + block_sec
        with self._cv:
            while not self._pending:
                remaining = deadline - self.clock()
                if remaining <= 0:
                    return None
                self._cv.wait(timeout=min(remaining, 0.1))
            aid = self._pending.pop(0)
            self._processing[aid] = self.clock() + self.lease_ttl
            return dict(self._tasks[aid])

    def heartbeat(self, aid):
        with self._lock:
            if aid in self._processing:
                self._processing[aid] = self.clock() + self.lease_ttl

    def ack(self, aid, result):
        with self._lock:
            self._processing.pop(aid, None)
            self._results[aid] = result

    def get_result(self, aid):
        with self._lock:
            return self._results.get(aid)

    def requeue_expired(self):
        requeued = []
        with self._cv:
            now = self.clock()
            for aid, expiry in list(self._processing.items()):
                if expiry <= now:
                    del self._processing[aid]
                    self._retries[aid] = self._retries.get(aid, 0) + 1
                    if self._retries[aid] > self.max_retries:
                        self._dead.append(aid)
                    else:
                        self._pending.append(aid)
                        requeued.append(aid)
                        self._cv.notify()
        return requeued

    def retries(self, aid: str) -> int:
        with self._lock:
            return self._retries.get(aid, 0)

    def cancel(self, unit_id):
        with self._lock:
            self._cancelled.add(unit_id)

    def is_cancelled(self, unit_id):
        with self._lock:
            return unit_id in self._cancelled

    def dead_letters(self):
        with self._lock:
            return list(self._dead)


class RedisQueue:
    """WorkQueue on Redis: pending/processing lists, lease keys with TTL, result/cancel keys.

    Keys: {p}:pending, {p}:processing, {p}:task:<aid>, {p}:retries:<aid>, {p}:lease:<aid>,
          {p}:done:<aid>, {p}:dead, {p}:cancel:<unit>
    """

    def __init__(
        self,
        url: str | None = None,
        lease_ttl_sec: int = 60,
        max_retries: int = 2,
        prefix: str = PREFIX,
    ):
        try:
            import redis
        except ImportError as e:  # pragma: no cover - import guard
            raise RuntimeError(
                "the redis backend needs the optional dependency: pip install -e '.[orchestrator]'"
            ) from e
        from codeagent.config import Config

        self.r = redis.Redis.from_url(url or Config.load().redis_url, decode_responses=True)
        self.lease_ttl = int(lease_ttl_sec)
        self.max_retries = max_retries
        self.p = prefix

    def _k(self, *parts) -> str:
        return ":".join((self.p, *parts))

    def enqueue(self, payload):
        aid = payload["aid"]
        pipe = self.r.pipeline()
        pipe.set(self._k("task", aid), json.dumps(payload))
        pipe.setnx(self._k("retries", aid), 0)
        pipe.lpush(self._k("pending"), aid)
        pipe.execute()

    def lease(self, worker_id, block_sec=2.0):
        aid = self.r.blmove(self._k("pending"), self._k("processing"), block_sec, "RIGHT", "LEFT")
        if aid is None:
            return None
        self.r.set(self._k("lease", aid), worker_id, ex=self.lease_ttl)
        raw = self.r.get(self._k("task", aid))
        return json.loads(raw) if raw else None

    def heartbeat(self, aid):
        self.r.expire(self._k("lease", aid), self.lease_ttl)

    def ack(self, aid, result):
        pipe = self.r.pipeline()
        pipe.set(self._k("done", aid), json.dumps(result))
        pipe.lrem(self._k("processing"), 0, aid)
        pipe.delete(self._k("lease", aid))
        pipe.execute()

    def get_result(self, aid):
        raw = self.r.get(self._k("done", aid))
        return json.loads(raw) if raw else None

    def requeue_expired(self):
        requeued = []
        for aid in self.r.lrange(self._k("processing"), 0, -1):
            if self.r.exists(self._k("lease", aid)):
                continue
            if self.r.exists(self._k("done", aid)):  # acked between scans
                self.r.lrem(self._k("processing"), 0, aid)
                continue
            retries = self.r.incr(self._k("retries", aid))
            self.r.lrem(self._k("processing"), 0, aid)
            if retries > self.max_retries:
                self.r.lpush(self._k("dead"), aid)
            else:
                self.r.lpush(self._k("pending"), aid)
                requeued.append(aid)
        return requeued

    def retries(self, aid: str) -> int:
        v = self.r.get(self._k("retries", aid))
        return int(v) if v else 0

    def cancel(self, unit_id):
        self.r.set(self._k("cancel", unit_id), 1)

    def is_cancelled(self, unit_id):
        return bool(self.r.exists(self._k("cancel", unit_id)))

    def dead_letters(self):
        return self.r.lrange(self._k("dead"), 0, -1)

    def flush(self) -> None:
        """Remove every key under this queue's prefix (fresh demo runs)."""
        cursor = 0
        while True:
            cursor, keys = self.r.scan(cursor, match=self.p + ":*", count=500)
            if keys:
                self.r.delete(*keys)
            if cursor == 0:
                break


def make_payload(
    run_id: str,
    unit_id: str,
    attempt_idx: int,
    kind: str,
    client: str,
    temperature: float = 0.0,
    extra: dict[str, Any] | None = None,
) -> dict:
    return {
        "aid": f"{run_id}/{unit_id}/{attempt_idx}",
        "run_id": run_id,
        "unit_id": unit_id,
        "attempt_idx": attempt_idx,
        "kind": kind,
        "client": client,
        "temperature": temperature,
        **(extra or {}),
    }
