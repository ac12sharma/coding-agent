"""codeagent CLI (Phase 0).

Commands:
  codeagent version
  codeagent config
  codeagent sandbox demo [--runner docker|local]
  codeagent sandbox run --repo DIR --test-cmd "..." [--patch FILE] [--runner ...] [-v]
  codeagent bench select [--n 25] [--split test] [--seed 0]
  codeagent bench show
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from codeagent import __version__
from codeagent.agent.loop import Agent
from codeagent.agent.task import demo_solution_script, demo_task
from codeagent.config import Config
from codeagent.models.llm import MockClient, OllamaError, get_client
from codeagent.sandbox.fixture import write_demo_repo
from codeagent.sandbox.runner import get_runner

BENCH_FILE = Path("benchmarks/lite_dev.json")
OK = "✓"
X = "✗"


def _cmd_version(_args) -> int:
    print(f"codeagent {__version__}")
    return 0


def _cmd_config(_args) -> int:
    for k, v in Config.load().as_dict().items():
        print(f"{k} = {v}")
    return 0


def _cmd_sandbox_demo(args) -> int:
    cfg = Config.load()
    runner_name = args.runner or cfg.sandbox_runner
    runner = get_runner(runner_name, cfg)
    print(f"[demo] runner={runner_name}  (tiny repo, one deliberately-failing test)\n")
    with tempfile.TemporaryDirectory() as td:
        demo = write_demo_repo(Path(td) / "repo")
        print("1) run tests on the buggy code           -> expect FAIL")
        try:
            _, before = runner.run_tests(repo_dir=demo.path, test_cmd=demo.test_cmd)
        except FileNotFoundError:
            print(f"   {X} runner {runner_name!r} unavailable — is Docker installed & running?")
            print("       try:  codeagent sandbox demo --runner local")
            return 2
        print(f"   {'FAIL ' + X if not before.ok else 'PASS ' + OK}  {before.summary_line()}")

        print("2) apply the one-line fix patch, re-run  -> expect PASS")
        _, after = runner.run_tests(
            repo_dir=demo.path, test_cmd=demo.test_cmd, patch=demo.fix_patch
        )
        print(f"   {'PASS ' + OK if after.ok else 'FAIL ' + X}  {after.summary_line()}")

    good = (not before.ok) and after.ok
    verdict = f"verified {OK}" if good else f"FAILED {X}"
    print(f"\n[demo] sandbox contract {verdict}: FAIL -> apply patch -> PASS")
    return 0 if good else 1


def _cmd_sandbox_run(args) -> int:
    cfg = Config.load()
    runner = get_runner(args.runner or cfg.sandbox_runner, cfg)
    patch = Path(args.patch).read_text() if args.patch else None
    exec_res, summary = runner.run_tests(repo_dir=args.repo, test_cmd=args.test_cmd, patch=patch)
    print(summary.summary_line())
    if args.verbose:
        print(exec_res.stdout)
        print(exec_res.stderr, file=sys.stderr)
    return 0 if summary.ok else 1


def _cmd_bench_fetch(args) -> int:
    from codeagent.sandbox.swebench import DATASET, fetch_lite

    n = fetch_lite(split=args.split)
    print(f"cached {n} instances of {DATASET}[{args.split}] under .cache/swebench/")
    return 0


def _cmd_bench_select(args) -> int:
    from codeagent.sandbox.swebench import DATASET, select_subset

    ids = select_subset(
        n=args.n, split=args.split, seed=args.seed, repos=[] if args.all_repos else None
    )
    BENCH_FILE.parent.mkdir(parents=True, exist_ok=True)
    BENCH_FILE.write_text(
        json.dumps(
            {"dataset": DATASET, "split": args.split, "seed": args.seed, "instance_ids": ids},
            indent=2,
        )
        + "\n"
    )
    print(f"wrote {len(ids)} instance ids to {BENCH_FILE}")
    return 0


def _cmd_bench_checkout(args) -> int:
    from codeagent.sandbox.envs import build_instance_image
    from codeagent.sandbox.repocache import RepoCache
    from codeagent.sandbox.swebench import get_instance

    inst = get_instance(args.instance_id, split=args.split)
    print(f"instance   {inst.instance_id}")
    print(f"repo       {inst.repo} @ {inst.base_commit[:12]}")
    print(f"fail→pass  {len(inst.fail_to_pass)} test(s), pass→pass {len(inst.pass_to_pass)}")
    path = RepoCache().checkout(inst.repo, inst.base_commit)
    print(f"checkout   {path}")
    if args.build_env:
        tag = build_instance_image(inst, path)
        print(f"env image  {tag}")
    return 0


def _cmd_bench_show(_args) -> int:
    if not BENCH_FILE.exists():
        print(f"{BENCH_FILE} not found — run: codeagent bench select --n 25")
        return 1
    data = json.loads(BENCH_FILE.read_text())
    ids = data.get("instance_ids", [])
    print(f"{data.get('dataset')} [{data.get('split')}] — {len(ids)} instances")
    for i in ids:
        print(f"  {i}")
    return 0


def _cmd_retrieve(args) -> int:
    from pathlib import Path

    from codeagent.eval.patchutils import files_in_patch
    from codeagent.retrieval.index import RepoIndex
    from codeagent.sandbox.repocache import RepoCache
    from codeagent.sandbox.swebench import get_instance

    inst = get_instance(args.instance_id, split=args.split)
    checkout = RepoCache().checkout(inst.repo, inst.base_commit)
    embedder = None
    if args.method in ("dense", "hybrid"):
        from codeagent.retrieval.dense import get_embedder

        embedder = get_embedder()
    idx_dir = Path(".cache") / "index" / f"{inst.repo.replace('/', '__')}@{inst.base_commit[:12]}"
    index = RepoIndex.build_or_load(checkout, idx_dir, embedder)
    query = args.query or inst.problem_statement
    gold = set(files_in_patch(inst.patch))
    print(f"instance {inst.instance_id}  ({len(index.chunks)} chunks, method={args.method})")
    print(f"query:   {query[:100]}{'...' if len(query) > 100 else ''}")
    print(f"gold:    {sorted(gold)}  (* = gold-file hit)\n")
    for rank, c in enumerate(index.search(query, k=args.k, method=args.method), 1):
        mark = "*" if c.path in gold else " "
        print(f"{mark} {rank:2d}. {c.path}:{c.start_line}-{c.end_line}  ({c.kind} {c.name})")
    return 0


def _cmd_retrieval_eval(args) -> int:
    from codeagent.eval.retrieval_eval import format_table, run_ab
    from codeagent.sandbox.swebench import load_lite

    ks = tuple(int(x) for x in args.k.split(","))
    methods = tuple(m.strip() for m in args.methods.split(","))
    if args.ids:
        ids = [i.strip() for i in args.ids.split(",")]
    else:
        ids = [i.instance_id for i in load_lite(split=args.split) if i.repo == args.repo]
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        print("no instances selected (try --ids or --repo)")
        return 2
    print(f"evaluating {len(ids)} instance(s), methods={list(methods)} ...")
    means, rows = run_ab(ids, methods=methods, ks=ks, split=args.split)
    print(format_table(means, rows, ks=ks, methods=methods))
    return 0


def _cmd_orch_run(args) -> int:
    from codeagent.orchestrator.controller import format_run

    cfg = Config.load()
    units = [u.strip() for u in args.instances.split(",")] if args.instances else ["demo"]
    kind = "instance" if args.instances else "demo"
    if args.backend == "local":
        from codeagent.orchestrator.local import run_local

        run = run_local(
            units,
            n=args.n,
            kind=kind,
            client=args.client,
            workers=args.workers,
            cfg=cfg,
            timeout_sec=args.timeout,
        )
    else:
        from codeagent.orchestrator.controller import run_best_of_n
        from codeagent.orchestrator.queue import RedisQueue

        queue = RedisQueue(
            cfg.redis_url, lease_ttl_sec=cfg.lease_ttl_sec, max_retries=cfg.max_attempt_retries
        )
        if args.flush:
            queue.flush()
        run = run_best_of_n(
            queue, units, n=args.n, kind=kind, client=args.client, cfg=cfg, timeout_sec=args.timeout
        )
    print(format_run(run))
    out = run.save(Path("runs") / "orch" / f"{run.run_id}.json")
    print(f"\nsaved -> {out}")
    return 0


def _cmd_serve(args) -> int:
    from codeagent.api.app import create_app

    static = args.static or ("dashboard/dist" if Path("dashboard/dist").is_dir() else None)
    app = create_app(runs_dir=args.runs_dir, static_dir=static)
    print(
        f"dashboard API on http://127.0.0.1:{args.port}  "
        f"(runs_dir={args.runs_dir}, static={static or 'none'})"
    )
    app.run(host="127.0.0.1", port=args.port, debug=False)
    return 0


def _cmd_worker(args) -> int:
    import uuid as _uuid

    from codeagent.orchestrator.queue import RedisQueue
    from codeagent.orchestrator.worker import Worker

    cfg = Config.load()
    queue = RedisQueue(
        cfg.redis_url, lease_ttl_sec=cfg.lease_ttl_sec, max_retries=cfg.max_attempt_retries
    )
    worker_id = args.id or f"w-{_uuid.uuid4().hex[:6]}"
    Worker(queue, worker_id, cfg).run_forever()
    return 0


def _cmd_eval_run(args) -> int:
    import time as _time

    from codeagent.eval.harness import evaluate_instance
    from codeagent.eval.runs import EvalRun, new_run_id
    from codeagent.sandbox.repocache import RepoCache
    from codeagent.sandbox.runner import get_runner
    from codeagent.sandbox.swebench import DATASET, get_instance, load_lite

    cfg = Config.load()
    if args.ids:
        ids = [i.strip() for i in args.ids.split(",")]
    else:
        ids = [i.instance_id for i in load_lite(split=args.split) if i.repo == args.repo]
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        print("no instances selected (try --ids or --repo)")
        return 2
    runner = get_runner(args.runner or cfg.sandbox_runner, cfg)
    cache = RepoCache()
    results = []
    for n, iid in enumerate(ids, 1):
        inst = get_instance(iid, split=args.split)
        patch = "" if args.patch == "empty" else inst.patch
        print(f"[{n}/{len(ids)}] {iid} (patch={args.patch}) ...")
        res = evaluate_instance(inst, patch, runner=runner, cache=cache, config=cfg, log=print)
        tag = "RESOLVED" if res.resolved else ("ERROR" if res.error else "unresolved")
        print(
            f"        {tag}  exit={res.exit_code}  {res.passed}p/{res.failed}f/{res.errors}e  "
            f"{res.duration_s:.0f}s" + (f"  [{res.error}]" if res.error else "")
        )
        results.append(res)
    run = EvalRun(new_run_id(args.patch), args.patch, DATASET, args.split, _time.time(), results)
    out = Path("runs") / f"{run.run_id}.json"
    run.save(out)
    print(f"\nresolve rate: {run.resolved}/{run.total} = {run.resolve_rate:.2f}   ->  {out}")
    return 0


def _cmd_eval_compare(args) -> int:
    from codeagent.eval.regression import compare_runs, format_compare
    from codeagent.eval.runs import EvalRun

    print(format_compare(compare_runs(EvalRun.load(args.base), EvalRun.load(args.new))))
    return 0


def _print_result(result) -> None:
    t = result.trace
    print(f"\nsolved={result.solved}  stop={result.stop_reason}  steps={t.steps}")
    print(
        f"tokens: {t.prompt_tokens} in / {t.completion_tokens} out   "
        f"tool_calls={t.tool_call_count} ({t.recovered_call_count} recovered)   "
        f"cost=${t.cost_usd:.4f}   wall={t.wall_time_s:.1f}s"
    )
    print("\n--- patch ---")
    print(result.patch.rstrip() or "(empty)")


def _cmd_solve_instance(args, cfg) -> int:
    from codeagent.agent.instance import prepare_instance_task
    from codeagent.eval.harness import evaluate_instance
    from codeagent.sandbox.repocache import RepoCache
    from codeagent.sandbox.swebench import get_instance

    inst = get_instance(args.instance, split=args.split)
    cache = RepoCache()
    task, retriever = prepare_instance_task(args.instance, cfg, split=args.split)
    feedback = task.test_cmd
    runner = get_runner("docker", cfg)
    try:
        client = get_client(cfg)
    except (NotImplementedError, OllamaError) as e:
        print(f"✗ {e}")
        return 2
    agent = Agent(
        client, cfg, runner=runner, log=None if args.quiet else print, retriever=retriever
    )
    print(
        f"[solve] instance={inst.instance_id} model={client.model} "
        f"feedback=oracle-files [{feedback}]\n"
    )
    result = agent.solve(task)
    _print_result(result)
    if args.save_trace:
        result.trace.save(args.save_trace)
        print(f"trace saved to {args.save_trace}")
    print("\n--- harness verdict (gold test_patch + FAIL_TO_PASS ∪ PASS_TO_PASS) ---")
    res = evaluate_instance(inst, result.patch, runner=runner, cache=cache, config=cfg)
    tag_ = "RESOLVED" if res.resolved else ("ERROR" if res.error else "unresolved")
    print(
        f"{tag_}  exit={res.exit_code}  {res.passed}p/{res.failed}f/{res.errors}e"
        + (f"  [{res.error}]" if res.error else "")
    )
    return 0 if res.resolved else 1


def _cmd_solve(args) -> int:
    cfg = Config.load()
    if args.instance:
        return _cmd_solve_instance(args, cfg)
    if args.task != "demo":
        print("Phase 1 provides one task: --task demo")
        return 2
    task = demo_task()
    runner_name = args.runner or "local"
    if args.mock:
        client = MockClient(demo_solution_script())
    else:
        try:
            client = get_client(cfg)
        except NotImplementedError as e:
            print(str(e))
            return 2
        except OllamaError as e:
            print(f"✗ {e}")
            return 2
    agent = Agent(
        client, cfg, runner=get_runner(runner_name, cfg), log=None if args.quiet else print
    )
    print(f"[solve] task={task.task_id} model={client.model} runner={runner_name}\n")
    try:
        result = agent.solve(task)
    except OllamaError as e:
        print(f"\n✗ {e}")
        return 2
    _print_result(result)
    if args.save_trace:
        result.trace.save(args.save_trace)
        print(f"\ntrace saved to {args.save_trace}")
    return 0 if result.solved else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="codeagent", description="$0 autonomous coding agent (Phase 0)."
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("version").set_defaults(func=_cmd_version)
    sub.add_parser("config", help="print resolved configuration").set_defaults(func=_cmd_config)

    sb = sub.add_parser("sandbox", help="isolated test sandbox")
    sbsub = sb.add_subparsers(dest="sandbox_cmd", required=True)
    d = sbsub.add_parser("demo", help="prove the sandbox contract on a tiny fixture")
    d.add_argument("--runner", choices=["docker", "local"], default=None)
    d.set_defaults(func=_cmd_sandbox_demo)
    r = sbsub.add_parser("run", help="run a test command against a repo dir")
    r.add_argument("--repo", required=True)
    r.add_argument("--test-cmd", required=True, dest="test_cmd")
    r.add_argument("--patch", default=None)
    r.add_argument("--runner", choices=["docker", "local"], default=None)
    r.add_argument("-v", "--verbose", action="store_true")
    r.set_defaults(func=_cmd_sandbox_run)

    b = sub.add_parser("bench", help="SWE-bench Lite dataset + instance management")
    bsub = b.add_subparsers(dest="bench_cmd", required=True)
    f = bsub.add_parser("fetch", help="download the dataset once into .cache/swebench/")
    f.add_argument("--split", default="test")
    f.set_defaults(func=_cmd_bench_fetch)
    s = bsub.add_parser("select", help="sample a dev subset into benchmarks/lite_dev.json")
    s.add_argument("--n", type=int, default=25)
    s.add_argument("--split", default="test")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument(
        "--all-repos",
        action="store_true",
        dest="all_repos",
        help="sample across all of Lite, not just repos with env specs",
    )
    s.set_defaults(func=_cmd_bench_select)
    bsub.add_parser("show", help="list the selected subset").set_defaults(func=_cmd_bench_show)
    c = bsub.add_parser(
        "checkout", help="materialize an instance: clone-cache + worktree @ base_commit"
    )
    c.add_argument("instance_id")
    c.add_argument("--split", default="test")
    c.add_argument(
        "--build-env",
        action="store_true",
        dest="build_env",
        help="also build the per-instance Docker env image",
    )
    c.set_defaults(func=_cmd_bench_checkout)

    sv = sub.add_parser("solve", help="run the single-agent loop on a task or real instance")
    sv.add_argument("--task", default="demo", help="task to solve (Phase 1: 'demo')")
    sv.add_argument(
        "--instance",
        default=None,
        metavar="ID",
        help="solve a real SWE-bench instance, then score it with the eval harness",
    )
    sv.add_argument("--split", default="test")
    sv.add_argument(
        "--mock",
        action="store_true",
        help="drive the loop with a scripted solution (no Ollama needed)",
    )
    sv.add_argument(
        "--runner", choices=["docker", "local"], default=None, help="test runner (default: local)"
    )
    sv.add_argument("--save-trace", default=None, dest="save_trace", metavar="PATH")
    sv.add_argument("-q", "--quiet", action="store_true")
    sv.set_defaults(func=_cmd_solve)

    rt = sub.add_parser("retrieve", help="show top-k retrieved chunks for an instance")
    rt.add_argument("instance_id")
    rt.add_argument("query", nargs="?", default=None, help="defaults to the issue text")
    rt.add_argument("--method", choices=["bm25", "dense", "hybrid"], default="hybrid")
    rt.add_argument("--k", type=int, default=10)
    rt.add_argument("--split", default="test")
    rt.set_defaults(func=_cmd_retrieve)

    re_ = sub.add_parser("retrieval-eval", help="recall@k A/B: bm25 vs dense vs hybrid")
    re_.add_argument("--ids", default=None, help="comma-separated ids (default: --repo instances)")
    re_.add_argument("--repo", default="psf/requests", help="repo to sample when --ids omitted")
    re_.add_argument("--methods", default="bm25,dense,hybrid")
    re_.add_argument("--k", default="1,5,10,20")
    re_.add_argument("--limit", type=int, default=None)
    re_.add_argument("--split", default="test")
    re_.set_defaults(func=_cmd_retrieval_eval)

    ev = sub.add_parser("eval", help="resolve-rate eval harness + regression compare")
    evsub = ev.add_subparsers(dest="eval_cmd", required=True)
    er = evsub.add_parser(
        "run", help="apply patch -> run gold FAIL_TO_PASS/PASS_TO_PASS -> resolve rate"
    )
    er.add_argument("--ids", default=None, help="comma-separated ids (default: --repo instances)")
    er.add_argument("--repo", default="psf/requests", help="repo to sample when --ids omitted")
    er.add_argument("--limit", type=int, default=None)
    er.add_argument(
        "--patch",
        choices=["gold", "empty"],
        default="gold",
        help="gold = reference fix (should resolve); empty = baseline (should not)",
    )
    er.add_argument("--runner", choices=["docker", "local"], default=None)
    er.add_argument("--split", default="test")
    er.set_defaults(func=_cmd_eval_run)
    ec = evsub.add_parser(
        "compare", help="regression compare two run records (newly resolved/broken)"
    )
    ec.add_argument("base")
    ec.add_argument("new")
    ec.set_defaults(func=_cmd_eval_compare)

    orc = sub.add_parser("orch", help="distributed best-of-N orchestrator")
    orcsub = orc.add_subparsers(dest="orch_cmd", required=True)
    orun = orcsub.add_parser("run", help="fan out N attempts per unit and select the best")
    orun.add_argument("--n", type=int, default=3)
    orun.add_argument(
        "--instances", default=None, help="comma-separated instance ids (default: the demo task)"
    )
    orun.add_argument("--client", choices=["mock", "ollama"], default="ollama")
    orun.add_argument("--backend", choices=["local", "redis"], default="local")
    orun.add_argument("--workers", type=int, default=2, help="local backend: worker threads")
    orun.add_argument("--timeout", type=float, default=None, help="run timeout (s)")
    orun.add_argument(
        "--flush", action="store_true", help="redis backend: clear queue state before the run"
    )
    orun.set_defaults(func=_cmd_orch_run)

    w = sub.add_parser("worker", help="run a queue worker (redis backend)")
    w.add_argument("--id", default=None)
    w.set_defaults(func=_cmd_worker)

    sv2 = sub.add_parser("serve", help="serve the dashboard API (and built React app if present)")
    sv2.add_argument("--port", type=int, default=8000)
    sv2.add_argument("--runs-dir", default="runs", dest="runs_dir")
    sv2.add_argument("--static", default=None, help="path to the built dashboard (dashboard/dist)")
    sv2.set_defaults(func=_cmd_serve)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, NotImplementedError) as e:
        print(f"✗ {e}")
        return 2
    except KeyError as e:
        print(f"✗ {e.args[0] if e.args else e}")
        return 2
