# codeagent

An autonomous coding agent that resolves real GitHub issues — built to run at **$0** on a
local open model, and engineered like a production system around it.

The model is the *cheap, swappable* part. The engineering around it is the point:

1. **Repo-aware retrieval (RAG)** — hybrid BM25 + dense embeddings to localize the change.
2. **A distributed best-of-N orchestrator** — N parallel agent attempts across a worker pool,
   with failure recovery, timeouts, and per-run cost caps.
3. **A rigorous eval harness** — resolve rate on SWE-bench Lite, regression tracking across
   prompt/model changes, and tracing (tokens, latency, tool calls) in a small React dashboard.

The agent's brain runs locally via **Ollama** (`qwen2.5-coder`) behind a pluggable interface,
so it swaps to a frontier API model (Claude Sonnet) with a **one-line config change**. A local
model resolves fewer issues than Sonnet would — that trade-off is deliberate and honest; the
resolve-rate number was never the deliverable, the system around the model is.

## Status: Phases 0–4 complete ✅

An autonomous coding agent, end to end, at **$0** on a local model:

- **Agent loop** — retrieve (BM25 search / read) → edit → run tests → iterate on local Ollama, with a
  tolerant tool-call parser that recovers a 3B model's near-misses (100% on the live run).
- **Repo-aware retrieval** — AST chunker + own BM25 + bge-small dense behind a pluggable embedder, RRF
  hybrid. BM25 recall@k is live; dense/hybrid A/B is pending capable hardware (Colab).
- **Isolated Docker sandbox** — network-off, capped cpu/mem, wall-clock timeout; per-repo env images.
- **Eval harness** — apply patch → gold `FAIL_TO_PASS`/`PASS_TO_PASS` → resolve rate; run records +
  regression compare. A genuine `resolved=True` on a real instance (`pylint-dev__pylint-6506`).
- **Distributed best-of-N orchestrator** — custom Redis work queue, worker pool, lease/heartbeat crash
  recovery, token budgets, solve-time-only selection.
- **React dashboard** — traces, resolve rates, best-of-N, and regression compare over the Flask API.

Two numbers are deferred to a ≥16GB machine / Colab (single commands, both documented): the dense/hybrid
recall@k A/B, and the real-instance best-of-N pass@1-vs-pass@3.

## Quickstart

```bash
python3 -m venv .venv && source .venv/bin/activate
make dev                       # install pytest/ruff
make test                      # unit tests (Docker not required)

make demo RUNNER=local         # see the sandbox contract without Docker:
#   1) run tests on the buggy code           -> FAIL ✗  0 passed, 1 failed ...
#   2) apply the one-line fix patch, re-run  -> PASS ✓  1 passed, 0 failed ...

make run ARGS="config"         # print resolved config
```

With Docker installed (the real, isolated path):

```bash
make build-sandbox             # build codeagent-sandbox:latest
make demo                      # same contract, now inside a container
```

Select a benchmark subset (needs the `[swebench]` extra, i.e. a py3.11/3.12 env):

```bash
make swebench
make run ARGS="bench select --n 25"   # writes benchmarks/lite_dev.json
make run ARGS="bench show"
```

> **Python 3.14 note.** 3.14 skips `.pth` files whose names start with `_`, which silently
> disables setuptools editable installs — so `pip install -e .` and the `codeagent` console
> script no-op on 3.14. The `make` targets sidestep this by running `python -m codeagent` with
> `PYTHONPATH=src`. On **Python 3.11/3.12** (recommended — the Phase 2 ML stack needs it too)
> `pip install -e .` and the `codeagent` command work normally.

## Running the agent (Phase 1)

The single-agent loop — **retrieve (search/read) → edit → run tests → iterate** — with a full
per-step trace (tokens, latency, tool calls, cost). See it work with **no Ollama and no Docker**,
via a scripted solve of a real off-by-one bug:

```bash
make solve-demo
# [solve] task=demo-median model=mock runner=local
# step 1: read_file
# step 2: edit
# step 3: run_tests
# done: solved=True stop=tests_passed steps=3
# --- patch ---   (unified diff of the fix)
```

To run it on the **real local model**, install Ollama and pull the model yourself (~2GB download),
then reinstall so the `httpx` dependency is present:

```bash
# 1) Install Ollama (macOS)
brew install ollama            # or download the app from https://ollama.com/download
ollama serve                   # start the server on :11434 (the desktop app also does this)

# 2) Pull the model (~2GB, instruct-tuned, fits 8GB RAM)
ollama pull qwen2.5-coder:3b
#    qwen2.5-coder:3b-instruct is the same model; set CODEAGENT_AGENT_MODEL to whatever you pull

# 3) Pull the httpx dep, then run the real loop
make dev
make run ARGS="solve --task demo --runner local --save-trace runs/demo.json"
```

The local model resolves fewer issues than a frontier model would — expected and fine; the point is
the engineering around the model. Swapping to a frontier API is one config change
(`CODEAGENT_LLM_PROVIDER=anthropic`) — that client is a drop-in for the same `LLMClient` interface,
wired when we do a comparison run.

### Measured: small-model tool-calling, fixed by engineering

The first live run (prompt `p1`, strict parser) produced **0 tool calls in 40 steps**: the 3B model
emits well-formed calls as plain/fenced JSON in the *text channel*, never Ollama's structured
`tool_calls` field. Diagnosis via replayed requests, then three scoped fixes — few-shot examples
(`p2`), a tolerant parser that only recovers calls naming an advertised tool, and a no-progress
guardrail. Re-run on the same live model (M1 8GB, 2026-07-11):

| | p1 + strict parser | p2 + recovery |
|---|---|---|
| tool calls | 0 / 40 steps | 4 (**4/4 recovered** from the text channel) |
| outcome | `solved=False`, `stop=max_steps`, 58s | `solved=True`, `stop=tests_passed`, 4 steps, 12.9s |

Recovery did 100% of the work — that rate is tracked in every trace (`recovered_tool_calls`), so
prompt/model changes show exactly how much the leniency is carrying. This is what makes a 3B model
viable as the agent brain at $0.

## Benchmark & sandboxed envs (Phase 2, slice A)

Real SWE-bench Lite instances, materialized and isolated on a laptop:

```bash
codeagent bench fetch                        # download Lite once -> .cache/swebench/ (needs .[swebench])
codeagent bench select --n 25                # sample a dev subset (repos we have env specs for)
codeagent bench checkout <id> --build-env    # clone-cache + worktree @ base_commit + build env image
```

- **Clone-cache** (gitignored `.cache/`): one bare clone per repo, cheap detached worktrees per `repo@sha`.
- **Self-built slim env images**, *not* SWE-bench's official per-instance images. The official images are
  3GB+ each and mostly x86_64 (QEMU-emulated on Apple silicon) — unusable at 8GB / arm64. Instead: one
  `python:3.x-slim` image per pure-Python repo family (django, flask, requests, pytest, sympy, sphinx,
  pylint). **Trade-off, stated plainly:** resolve rate is on a Lite *subset* with self-built envs, not the
  official harness — exact parity is future work / a bigger machine. The eval stays real: real repos, real
  gold `FAIL_TO_PASS` tests, real network-off Docker isolation.

## Repo-aware retrieval (Phase 2, slice B)

AST chunker → own BM25 + bge-small dense (behind a pluggable `Embedder`) → RRF hybrid, indexed per
`repo@sha`; the agent's `search` tool uses it. Recall@k asks: does retrieval surface the files the gold
patch edits?

```bash
codeagent retrieve <id> "query" --method hybrid   # eyeball top-k, gold-file hits marked *
codeagent retrieval-eval                          # recall@k A/B: bm25 vs dense vs hybrid
```

- **BM25 recall@k, live on 6 requests instances: 0.50 / 0.67 / 0.67 / 0.67** (@1/3/5/10).
- **Dense & hybrid recall@k: pending capable hardware.** The fastembed/ONNX backend is implemented and
  unit-tested, but the 8GB dev laptop can't page in onnxruntime; the 3-way A/B runs with one command
  (`codeagent retrieval-eval`) on a ≥16GB machine / Colab and will be folded in here.

## Eval harness (Phase 2, slice C)

Resolve-rate evaluation on real SWE-bench instances, in the network-off Docker sandbox:

```bash
codeagent eval run --patch gold  --repo psf/requests --limit 1   # reference fix -> RESOLVED
codeagent eval run --patch empty --repo psf/requests --limit 1   # baseline     -> unresolved
codeagent eval compare runs/<A>.json runs/<B>.json               # newly-resolved / newly-broken
```

- Applies the candidate patch **+ the gold `test_patch`**, runs `FAIL_TO_PASS ∪ PASS_TO_PASS`, and marks
  an instance **resolved** iff every one of those tests passes.
- Each run is a JSON record (`runs/`, gitignored) with per-instance results + resolve rate; `eval compare`
  diffs two runs for regressions. `--patch gold/empty` validates the harness deterministically; the agent's
  real resolve rate is the same code path with the agent's patch.

**Validated live on a real instance** (`pylint-dev__pylint-6506`, network-off Docker, M1 8GB):

| patch | verdict | gold tests |
|---|---|---|
| gold (reference fix) | **RESOLVED** | 8p / 0f |
| empty (baseline) | unresolved | 6p / 2f — exactly the 2 `FAIL_TO_PASS` |
| **agent** (qwen2.5-coder:3b, 12 steps, $0) | unresolved | 6p / 2f |

The harness discriminates precisely, and the end-to-end agent path works: `codeagent solve --instance
<id>` runs retrieve → edit → test on the real repo, then scores the patch with the harness. In its first
live attempt the 3B agent **localized the exact file and line** the gold fix touches
(`config_initialization.py`, the `_UnrecognizedOptionError` raise) with 12/12 tool calls recovered —
but wrote the wrong fix. That's the honest baseline: the infrastructure is validated; the model is the
swappable weak link, which is the design thesis. (Agent feedback uses the F2P test *files* as they exist
at base_commit — labeled "oracle-files"; the gold `test_patch` is never shown to the agent.)

## Prerequisites & machine notes

- **Docker Desktop** — required for the isolated sandbox and for `docker-compose` from Phase 3.
  Not needed for `--runner local`. *(Not yet installed on this machine.)*
- **Python** — Phase 0 runtime is stdlib-only and runs on 3.11+ (incl. 3.14). The retrieval
  phase pulls `torch`/`faiss`/`sentence-transformers`, which currently lack 3.14 wheels — plan
  a **Python 3.11 or 3.12 venv** before Phase 2.
- **Ollama** (Phase 1) — runs natively on the host (Metal); Dockerized workers reach it at
  `host.docker.internal:11434`. On 8GB RAM the default model is `qwen2.5-coder:3b-instruct`
  (`CODEAGENT_AGENT_MODEL`); drop to `1.5b` if Docker is also running, raise on bigger machines.

## Configuration

All config is env-driven (`CODEAGENT_*`, optionally via `.env`). See `.env.example`.
`codeagent config` prints the resolved values. The brain swap is a single key:
`CODEAGENT_LLM_PROVIDER=ollama|anthropic`.

## Layout

```
src/codeagent/
  config.py            env-driven config (brain + sandbox + budgets)
  cli.py               argparse CLI
  sandbox/
    runner.py          Docker (isolated) + Local runners; host-side patch staging
    parse.py           pytest output -> TestSummary
    swebench.py        SWE-bench Lite loading + subset sampling
    fixture.py         the tiny FAIL->PASS demo repo
benchmarks/lite_dev.json   sampled dev subset
tests/                     unit tests
Dockerfile.sandbox         base sandbox image
```

## Distributed best-of-N orchestrator (Phase 3)

A thin **custom work queue** (no Celery/RQ — the queue semantics are the point) behind one
interface with two backends: `MemoryQueue` (in-process, unit-testable) and `RedisQueue`.

- **At-least-once delivery + idempotent attempts**: results are keyed by attempt id
  (`run/unit/idx`), so a rare double-execution overwrites rather than double-counts.
- **Crash recovery**: workers heartbeat their lease (TTL key); if a worker dies, the
  controller's reaper requeues the attempt; after `max_retries` it dead-letters.
- **Budgets**: per-instance and per-run token caps — over cap, remaining attempts are
  cancelled via a queue flag that workers check at lease time.
- **Selection** uses solve-time signals only (self-verify, then fewest steps/tokens); the
  summary records `oracle_solved` (any attempt) alongside the selected result, so pass@k vs
  selected is measurable. Attempt 0 runs at temperature 0, the rest at 0.7 for diversity.
- **Inference gating**: each worker runs one attempt at a time, so on the Redis backend the
  pool size *is* the inference concurrency; the local backend's threads share a process-wide
  semaphore (`GatedClient`) so only model calls contend — test runs stay parallel.

```bash
make orch-demo                                # local backend, mock client, best-of-3
docker compose up -d redis                    # or a host redis
codeagent worker --id w1 &                    # start workers (N workers = N-way inference)
codeagent orch run --backend redis --n 3 --client mock --flush
codeagent orch run --backend redis --n 3 --instances pylint-dev__pylint-6506  # real instance
```

**Verified live** (host Redis, mock attempts): killed a worker mid-attempt with `kill -9` —
its lease expired, the controller logged `requeued expired lease(s)`, and a second worker
completed the recovered attempt: `requeues=1, cancelled=0, dead=0`, 3/3 done. Queue
semantics (lease/expiry/dead-letter/heartbeat), budget cancellation, selection, and the
local end-to-end path are unit-tested without Redis.

## Dashboard (Phase 4)

A React dashboard over the traces and run records, served by the same Flask API.

```bash
make dashboard-install     # once: npm deps (~15s; no chart libs)
make dashboard-build       # build -> dashboard/dist
make serve                 # Flask serves the API + built dashboard on :8000 -> open localhost:8000
```

Live-reload dev (API + Vite side by side):

```bash
codeagent serve &          # API on :8000
make dashboard-dev         # Vite on :5173, proxies /api -> :8000
```

- **Overview** — KPI tiles (recovered-call rate, tokens, tool calls, cost) + a runs list across
  traces, eval runs, and best-of-N runs.
- **Trace detail** — per-step timeline: tool calls, tokens, latency, and recovered-from-text flags.
- **Best-of-N detail** — per-attempt table with the selected pick + requeues / cancelled / dead.
- **Compare** — regression between two eval runs: resolve-rate Δ + newly-resolved / newly-broken.

API (read-only over `runs/`): `/api/runs`, `/api/runs/<id>`, `/api/metrics`, `/api/compare`.

**Demo Mode (offline fallback).** The dashboard is a static bundle, so it can be hosted without a
backend (e.g. on Vercel). The API client attempts the real endpoint first and, only if it is
unreachable (network error / 404 / non-2xx), falls back to a bundled sample dataset
([`dashboard/src/mockData.ts`](dashboard/src/mockData.ts)) that mirrors the API's exact schema. A
`Demo Mode` pill appears in the top bar while mock data is being served; a live backend clears it
and behaves identically. Purely a client-side safety net — no app, agent, or API code is involved.

## Roadmap

| Phase | Ships |
|------|-------|
| **0 ✅** | sandbox + skeleton |
| **1 ✅** | single-agent loop (retrieve→edit→run tests→iterate) on local Ollama |
| **2 ✅** | hybrid retrieval + eval harness (resolve rate, localization recall@k) |
| **3 ✅** | distributed best-of-N orchestrator (Redis queue, worker pool, caps, recovery) |
| **4 ✅** | Flask API + React dashboard: traces, runs, regression compare |
| 5 | full Lite run + polish; (stretch) custom PR-mined benchmark |
