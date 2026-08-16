"""Controller: fan out N attempts per unit, reap dead workers' leases, enforce budgets,
gather results, select a winner per unit using solve-time signals only.

Budgets: when a unit's completed-attempt tokens exceed `per_instance_token_cap` (or the run
total exceeds `per_run_token_cap`), remaining attempts are cancelled via the queue's cancel
flag — workers ack them as "cancelled" without executing.

Selection never sees held-out gold tests: it prefers attempts whose *self-verification*
passed, tie-breaking by fewer steps then fewer tokens. `oracle_solved` (did ANY attempt
self-verify?) is recorded alongside so pass@k vs selected can be compared later.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from codeagent.config import Config
from codeagent.orchestrator.queue import make_payload


def select_best(attempts: list[dict]) -> dict | None:
    """Pick the winning attempt from completed ones. Solve-time signals only."""
    done = [a for a in attempts if a.get("status") == "done"]
    if not done:
        return None
    solved = [a for a in done if a.get("solved")]
    pool = solved or done
    return min(pool, key=lambda a: (a.get("steps", 1 << 30), a.get("total_tokens", 1 << 30)))


@dataclass
class OrchestratorRun:
    run_id: str
    n: int
    units: list[str]
    results: dict[str, list[dict]] = field(default_factory=dict)  # unit -> attempt results
    selections: dict[str, dict | None] = field(default_factory=dict)
    dead: list[str] = field(default_factory=list)
    requeues: int = 0
    cancelled: int = 0

    def summary(self) -> dict:
        units = []
        for unit in self.units:
            attempts = self.results.get(unit, [])
            sel = self.selections.get(unit)
            units.append(
                {
                    "unit_id": unit,
                    "attempts": attempts,
                    "selected_aid": sel["aid"] if sel else None,
                    "selected_solved": bool(sel and sel.get("solved")),
                    "oracle_solved": any(a.get("solved") for a in attempts),
                    "tokens": sum(a.get("total_tokens", 0) for a in attempts),
                }
            )
        return {
            "run_id": self.run_id,
            "n": self.n,
            "selected_solve_rate": (
                sum(u["selected_solved"] for u in units) / len(units) if units else 0.0
            ),
            "oracle_solve_rate": (
                sum(u["oracle_solved"] for u in units) / len(units) if units else 0.0
            ),
            "requeues": self.requeues,
            "cancelled": self.cancelled,
            "dead": self.dead,
            "units": units,
        }

    def save(self, path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.summary(), indent=2) + "\n")
        return p


def run_best_of_n(
    queue,
    units: list[str],
    *,
    n: int,
    kind: str,
    client: str,
    cfg: Config | None = None,
    run_id: str | None = None,
    poll_sec: float = 0.5,
    timeout_sec: float | None = None,
    log=print,
) -> OrchestratorRun:
    """Enqueue n attempts per unit, then reap/poll/enforce budgets until all settle."""
    cfg = cfg or Config.load()
    run_id = run_id or time.strftime("orch-%Y%m%d-%H%M%S")
    run = OrchestratorRun(run_id=run_id, n=n, units=list(units))
    aids: dict[str, list[str]] = {}
    for unit in units:
        aids[unit] = []
        for i in range(n):
            # temperature 0 for attempt 0 (deterministic best shot), >0 after for diversity
            payload = make_payload(
                run_id, unit, i, kind, client, temperature=0.0 if i == 0 else 0.7
            )
            queue.enqueue(payload)
            aids[unit].append(payload["aid"])
    log(f"[controller] {run_id}: enqueued {n} attempt(s) x {len(units)} unit(s)")

    pending = {aid for unit_aids in aids.values() for aid in unit_aids}
    settled: dict[str, dict] = {}
    run_tokens = 0
    start = time.monotonic()
    while pending:
        if timeout_sec and time.monotonic() - start > timeout_sec:
            log(f"[controller] run timeout with {len(pending)} attempt(s) outstanding")
            break
        requeued = queue.requeue_expired()
        if requeued:
            run.requeues += len(requeued)
            log(f"[controller] requeued expired lease(s): {', '.join(requeued)}")
        for aid in list(pending):
            res = queue.get_result(aid)
            if res is None:
                continue
            pending.discard(aid)
            settled[aid] = res
            if res.get("status") == "cancelled":
                run.cancelled += 1
            run_tokens += res.get("total_tokens", 0)
            unit = res["unit_id"]
            unit_tokens = sum(settled[a].get("total_tokens", 0) for a in aids[unit] if a in settled)
            if unit_tokens > cfg.per_instance_token_cap and not queue.is_cancelled(unit):
                log(f"[controller] unit {unit} over token cap ({unit_tokens}) — cancelling rest")
                queue.cancel(unit)
        if run_tokens > cfg.per_run_token_cap:
            log(f"[controller] RUN over token cap ({run_tokens}) — cancelling all units")
            for unit in units:
                if not queue.is_cancelled(unit):
                    queue.cancel(unit)
        dead = set(queue.dead_letters())
        newly_dead = dead & pending
        for aid in newly_dead:
            pending.discard(aid)
            run.dead.append(aid)
            log(f"[controller] dead-lettered after max retries: {aid}")
        time.sleep(poll_sec)

    for unit in units:
        unit_results = [settled[a] for a in aids[unit] if a in settled]
        run.results[unit] = unit_results
        run.selections[unit] = select_best(unit_results)
    return run


def format_run(run: OrchestratorRun) -> str:
    s = run.summary()
    out = [
        f"\nrun {s['run_id']}  (best-of-{s['n']}, {len(s['units'])} unit(s))",
        f"  selected solve rate: {s['selected_solve_rate']:.2f}   "
        f"oracle (any attempt): {s['oracle_solve_rate']:.2f}",
        f"  requeues={s['requeues']}  cancelled={s['cancelled']}  dead={len(s['dead'])}",
    ]
    for u in s["units"]:
        out.append(f"\n  {u['unit_id']}  tokens={u['tokens']}")
        for a in u["attempts"]:
            mark = "»" if a["aid"] == u["selected_aid"] else " "
            solved = "solved" if a.get("solved") else "unsolved"
            extra = (
                f"steps={a.get('steps')} tok={a.get('total_tokens')} {a.get('wall_time_s', 0)}s"
                if a["status"] == "done"
                else a.get("error", "")
            )
            out.append(
                f"   {mark} #{a['attempt_idx']} [{a.get('worker_id', '?')}] "
                f"{a['status']:9s} {solved:8s} {extra}"
            )
    return "\n".join(out)
