"""Flask API for the dashboard. Read-only over runs/; a dev CORS header lets the Vite dev
server call it cross-origin. `create_app` is a factory so tests point it at a fixture dir."""

from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from codeagent.api.store import RunStore


def create_app(runs_dir: str = "runs", static_dir: str | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    store = RunStore(runs_dir)

    @app.after_request
    def _cors(resp):
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/runs")
    def runs():
        return jsonify(store.list())

    @app.get("/api/runs/<run_id>")
    def run(run_id):
        rec = store.get(run_id)
        return (jsonify(rec), 200) if rec else ({"error": "run not found"}, 404)

    @app.get("/api/metrics")
    def metrics():
        return jsonify(store.aggregate())

    @app.get("/api/compare")
    def compare():
        from codeagent.eval.regression import compare_runs
        from codeagent.eval.runs import EvalRun

        base = store.get(request.args.get("base", ""))
        new = store.get(request.args.get("new", ""))
        if not base or not new:
            return {"error": "run not found"}, 404
        if base["kind"] != "eval" or new["kind"] != "eval":
            return {"error": "compare requires two eval runs"}, 400
        return jsonify(
            compare_runs(EvalRun.from_dict(base["data"]), EvalRun.from_dict(new["data"]))
        )

    # Serve the built React app (Slice C) when present; API routes take precedence.
    # Resolve to absolute: send_from_directory treats a relative dir as relative to the app's
    # package path (src/codeagent), not the CWD.
    if static_dir and Path(static_dir).is_dir():
        static_root = Path(static_dir).resolve()

        @app.get("/", defaults={"path": "index.html"})
        @app.get("/<path:path>")
        def spa(path):
            target = path if (static_root / path).is_file() else "index.html"
            return send_from_directory(static_root, target)

    return app
