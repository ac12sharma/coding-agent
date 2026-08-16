"""Orchestrator tests: queue semantics (lease/expiry/dead-letter), selection, budget
cancellation, and local best-of-N end-to-end with the mock agent. No Redis required."""

import threading
import time

from codeagent.config import Config
from codeagent.orchestrator.controller import run_best_of_n, select_best
from codeagent.orchestrator.local import run_local
from codeagent.orchestrator.queue import MemoryQueue, make_payload
from codeagent.orchestrator.worker import Worker


def _payload(i=0, unit="u1", run="r1"):
    return make_payload(run, unit, i, kind="demo", client="mock")


def test_queue_lease_ack_roundtrip():
    q = MemoryQueue()
    q.enqueue(_payload())
    got = q.lease("w1")
    assert got["aid"] == "r1/u1/0"
    q.ack(got["aid"], {"status": "done"})
    assert q.get_result("r1/u1/0") == {"status": "done"}
    assert q.lease("w1", block_sec=0.05) is None  # queue drained


def test_queue_expired_lease_requeues_then_dead_letters():
    t = [0.0]
    q = MemoryQueue(lease_ttl_sec=10, max_retries=1, clock=lambda: t[0])
    q.enqueue(_payload())
    assert q.lease("w1")["aid"] == "r1/u1/0"
    assert q.requeue_expired() == []  # lease still live
    t[0] = 11  # worker died: lease expired
    assert q.requeue_expired() == ["r1/u1/0"]  # retry 1 -> back to pending
    assert q.lease("w2")["aid"] == "r1/u1/0"
    t[0] = 22
    assert q.requeue_expired() == []  # retry 2 > max_retries -> dead-letter
    assert q.dead_letters() == ["r1/u1/0"]


def test_queue_heartbeat_keeps_lease_alive():
    t = [0.0]
    q = MemoryQueue(lease_ttl_sec=10, max_retries=1, clock=lambda: t[0])
    q.enqueue(_payload())
    q.lease("w1")
    t[0] = 8
    q.heartbeat("r1/u1/0")  # slow-but-alive worker refreshes
    t[0] = 15  # would have expired without the heartbeat
    assert q.requeue_expired() == []


def test_worker_acks_cancelled_without_executing():
    q = MemoryQueue()
    q.cancel("u1")
    executed = []

    def executor(payload, cfg, wid):
        executed.append(payload["aid"])
        return {}

    w = Worker(q, "w1", Config(), executor=executor, log=lambda *_: None)
    q.enqueue(_payload())
    w.run_one(q.lease("w1"))
    assert executed == []
    assert q.get_result("r1/u1/0")["status"] == "cancelled"


def test_select_best_prefers_solved_fewest_steps():
    a = {"aid": "a", "status": "done", "solved": False, "steps": 2, "total_tokens": 10}
    b = {"aid": "b", "status": "done", "solved": True, "steps": 9, "total_tokens": 99}
    c = {"aid": "c", "status": "done", "solved": True, "steps": 4, "total_tokens": 50}
    err = {"aid": "e", "status": "error", "solved": False}
    assert select_best([a, b, c, err])["aid"] == "c"
    assert select_best([a, err])["aid"] == "a"  # no solved -> best-effort done attempt
    assert select_best([err]) is None


def test_local_best_of_n_end_to_end_mock():
    run = run_local(
        ["demo"],
        n=3,
        kind="demo",
        client="mock",
        workers=2,
        cfg=Config(),
        log=lambda *_: None,
        timeout_sec=60,
    )
    s = run.summary()
    assert s["selected_solve_rate"] == 1.0
    assert s["oracle_solve_rate"] == 1.0
    u = s["units"][0]
    assert len(u["attempts"]) == 3
    assert all(a["status"] == "done" for a in u["attempts"])
    workers_seen = {a["worker_id"] for a in u["attempts"]}
    assert workers_seen <= {"local-0", "local-1"} and workers_seen


def test_gated_client_serializes_inference():
    from codeagent.orchestrator.worker import GatedClient

    live = []
    peak = []

    class Inner:
        model = "m"

        def complete(self, *a, **kw):
            live.append(1)
            peak.append(len(live))
            time.sleep(0.05)
            live.pop()
            return "resp"

    gated = GatedClient(Inner(), threading.BoundedSemaphore(1))
    threads = [threading.Thread(target=gated.complete) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max(peak) == 1  # never two model calls in flight


def test_budget_cap_cancels_remaining_attempts():
    cfg = Config(per_instance_token_cap=100, per_run_token_cap=10_000)
    q = MemoryQueue(lease_ttl_sec=60, max_retries=2)

    def executor(payload, cfg_, wid):
        time.sleep(0.3)  # let the controller observe result i before attempt i+1 finishes
        return {
            "aid": payload["aid"],
            "unit_id": payload["unit_id"],
            "attempt_idx": payload["attempt_idx"],
            "worker_id": wid,
            "status": "done",
            "solved": False,
            "steps": 1,
            "total_tokens": 500,
            "cost_usd": 0.0,
            "wall_time_s": 0.3,
        }  # 500 > cap

    w = Worker(q, "w1", cfg, executor=executor, log=lambda *_: None)
    t = threading.Thread(target=w.run_forever, daemon=True)
    t.start()
    try:
        run = run_best_of_n(
            q,
            ["u1"],
            n=3,
            kind="demo",
            client="mock",
            cfg=cfg,
            poll_sec=0.05,
            timeout_sec=30,
            log=lambda *_: None,
        )
    finally:
        w.stop()
    s = run.summary()
    statuses = [a["status"] for a in s["units"][0]["attempts"]]
    assert statuses.count("cancelled") >= 1  # cap tripped, later attempts never executed
    assert len(statuses) == 3  # every attempt settled (done or cancelled)
