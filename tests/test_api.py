"""Slice A tests: the read-only dashboard API over a fixture runs/ dir (Flask test client)."""

import json

import pytest

pytest.importorskip("flask")

from codeagent.api.app import create_app
from codeagent.api.store import classify

TRACE = {
    "task_id": "pylint-dev__pylint-6506",
    "model": "qwen2.5-coder:3b",
    "prompt_version": "p2",
    "solved": False,
    "stop_reason": "max_steps",
    "steps": 12,
    "totals": {
        "prompt_tokens": 38532,
        "completion_tokens": 486,
        "total_tokens": 39018,
        "cost_usd": 0.0,
        "tool_calls": 12,
        "recovered_tool_calls": 12,
        "wall_time_s": 88.6,
    },
    "calls": [
        {
            "step": 1,
            "model": "m",
            "prompt_tokens": 140,
            "completion_tokens": 20,
            "latency_ms": 3.0,
            "tool_calls": ["read_file"],
            "cost_usd": 0.0,
            "recovered_calls": 1,
            "text": "...",
        }
    ],
}
EVAL_EMPTY = {
    "run_id": "r-empty",
    "label": "empty",
    "dataset": "SWE-bench_Lite",
    "split": "test",
    "created_at": 1.0,
    "resolve_rate": 0.0,
    "resolved": 0,
    "total": 1,
    "results": [
        {
            "instance_id": "pylint-dev__pylint-6506",
            "resolved": False,
            "exit_code": 1,
            "passed": 6,
            "failed": 2,
            "errors": 0,
            "duration_s": 1.0,
            "error": None,
        }
    ],
}
EVAL_GOLD = {
    "run_id": "r-gold",
    "label": "gold",
    "dataset": "SWE-bench_Lite",
    "split": "test",
    "created_at": 2.0,
    "resolve_rate": 1.0,
    "resolved": 1,
    "total": 1,
    "results": [
        {
            "instance_id": "pylint-dev__pylint-6506",
            "resolved": True,
            "exit_code": 0,
            "passed": 8,
            "failed": 0,
            "errors": 0,
            "duration_s": 1.0,
            "error": None,
        }
    ],
}
ORCH = {
    "run_id": "orch-1",
    "n": 3,
    "selected_solve_rate": 1.0,
    "oracle_solve_rate": 1.0,
    "requeues": 1,
    "cancelled": 0,
    "dead": [],
    "units": [{"unit_id": "demo", "attempts": []}],
}


@pytest.fixture
def client(tmp_path):
    (tmp_path / "trace.json").write_text(json.dumps(TRACE))
    (tmp_path / "r-empty.json").write_text(json.dumps(EVAL_EMPTY))
    (tmp_path / "r-gold.json").write_text(json.dumps(EVAL_GOLD))
    (tmp_path / "orch").mkdir()
    (tmp_path / "orch" / "orch-1.json").write_text(json.dumps(ORCH))
    return create_app(runs_dir=str(tmp_path)).test_client()


def test_classify_by_shape():
    assert classify(TRACE) == "trace"
    assert classify(EVAL_GOLD) == "eval"
    assert classify(ORCH) == "orch"


def test_health(client):
    assert client.get("/api/health").get_json() == {"status": "ok"}


def test_runs_list_classifies_all_kinds(client):
    kinds = {i["id"]: i["kind"] for i in client.get("/api/runs").get_json()}
    assert kinds["trace"] == "trace"
    assert kinds["r-gold"] == "eval"
    assert kinds["orch-1"] == "orch"


def test_run_detail_and_404(client):
    rec = client.get("/api/runs/trace").get_json()
    assert rec["kind"] == "trace"
    assert rec["data"]["totals"]["recovered_tool_calls"] == 12
    assert client.get("/api/runs/nope").status_code == 404


def test_metrics_aggregate(client):
    m = client.get("/api/metrics").get_json()
    assert m["traces"] == 1 and m["evals"] == 2 and m["orch"] == 1
    assert m["total_tokens"] == 39018
    assert m["recovered_call_rate"] == 1.0  # 12/12


def test_compare_two_eval_runs(client):
    c = client.get("/api/compare?base=r-empty&new=r-gold").get_json()
    assert c["newly_resolved"] == ["pylint-dev__pylint-6506"]
    assert c["newly_broken"] == []
    assert c["delta"] == 1.0


def test_compare_rejects_non_eval(client):
    assert client.get("/api/compare?base=trace&new=r-gold").status_code == 400
