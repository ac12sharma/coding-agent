"""Discover and classify the JSON artifacts under runs/ into a uniform shape for the API.

Three record kinds are produced across the pipeline, distinguished by their shape (no schema
version needed for what we've written so far):
  - trace : agent run (`solve --save-trace`)  — has `calls` + `totals`
  - orch  : orchestrator run                  — has `units`
  - eval  : resolve-rate run (`eval run`)      — has `results` + `resolve_rate`
"""

from __future__ import annotations

import json
from pathlib import Path


def classify(d: dict) -> str:
    if "calls" in d and "totals" in d:
        return "trace"
    if "units" in d:
        return "orch"
    if "results" in d and "resolve_rate" in d:
        return "eval"
    return "unknown"


def summarize(kind: str, d: dict, run_id: str, created_at: float) -> dict:
    base = {"id": run_id, "kind": kind, "created_at": created_at, "title": run_id, "metrics": {}}
    if kind == "trace":
        t = d.get("totals", {})
        base["title"] = d.get("task_id", run_id)
        base["metrics"] = {
            "model": d.get("model"),
            "solved": d.get("solved"),
            "stop_reason": d.get("stop_reason"),
            "steps": d.get("steps"),
            "total_tokens": t.get("total_tokens"),
            "tool_calls": t.get("tool_calls"),
            "recovered_tool_calls": t.get("recovered_tool_calls"),
            "wall_time_s": t.get("wall_time_s"),
            "cost_usd": t.get("cost_usd"),
        }
    elif kind == "eval":
        base["title"] = d.get("label", run_id)
        base["metrics"] = {
            "resolve_rate": d.get("resolve_rate"),
            "resolved": d.get("resolved"),
            "total": d.get("total"),
            "dataset": d.get("dataset"),
        }
    elif kind == "orch":
        base["title"] = d.get("run_id", run_id)
        base["metrics"] = {
            "n": d.get("n"),
            "selected_solve_rate": d.get("selected_solve_rate"),
            "oracle_solve_rate": d.get("oracle_solve_rate"),
            "requeues": d.get("requeues"),
            "cancelled": d.get("cancelled"),
            "dead": len(d.get("dead", [])),
            "units": len(d.get("units", [])),
        }
    return base


class RunStore:
    def __init__(self, runs_dir: str | Path = "runs"):
        self.root = Path(runs_dir)

    def _files(self) -> list[Path]:
        if not self.root.exists():
            return []
        return sorted(self.root.rglob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)

    def _load(self, p: Path) -> dict | None:
        try:
            return json.loads(p.read_text())
        except (json.JSONDecodeError, OSError):
            return None

    def list(self) -> list[dict]:
        out = []
        for p in self._files():
            d = self._load(p)
            if d is not None:
                out.append(summarize(classify(d), d, p.stem, p.stat().st_mtime))
        return out

    def get(self, run_id: str) -> dict | None:
        for p in self._files():
            if p.stem == run_id:
                d = self._load(p)
                if d is None:
                    return None
                return {
                    "id": run_id,
                    "kind": classify(d),
                    "created_at": p.stat().st_mtime,
                    "data": d,
                }
        return None

    def aggregate(self) -> dict:
        items = self.list()
        traces = [i for i in items if i["kind"] == "trace"]
        calls = sum(t["metrics"].get("tool_calls") or 0 for t in traces)
        recovered = sum(t["metrics"].get("recovered_tool_calls") or 0 for t in traces)
        return {
            "runs": len(items),
            "traces": len(traces),
            "evals": sum(1 for i in items if i["kind"] == "eval"),
            "orch": sum(1 for i in items if i["kind"] == "orch"),
            "total_tokens": sum(t["metrics"].get("total_tokens") or 0 for t in traces),
            "cost_usd": round(sum(t["metrics"].get("cost_usd") or 0 for t in traces), 6),
            "tool_calls": calls,
            "recovered_tool_calls": recovered,
            "recovered_call_rate": round(recovered / calls, 4) if calls else 0.0,
        }
