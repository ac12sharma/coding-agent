// Offline fallback dataset — a passive, client-side safety net.
//
// When the Flask API is unreachable (e.g. the static bundle is hosted on Vercel with no backend
// running), the api client in ./api catches the failure and serves these fixtures so the UI
// renders populated, representative metrics instead of an "API unreachable" banner. Nothing here
// runs when a live backend answers.
//
// Shapes mirror exactly what the backend derives on its own: RunStore.summarize / .get /
// .aggregate (src/codeagent/api/store.py) and eval.regression.compare_runs. To stay faithful we
// derive the run summaries, the detail map, the aggregate metrics, and the compare result from a
// single `entries` registry — the same way the backend derives everything from the JSON files in
// runs/. Numbers are modelled on real runs/ artifacts (pylint-dev__pylint-6506, the best-of-3
// demo orchestrator run, gold-vs-baseline eval).

import type {
  EvalData,
  EvalResult,
  Kind,
  Metrics,
  OrchData,
  RunDetail,
  RunSummary,
  TraceCall,
  TraceData,
} from "./api";

// timestamps are relative to load so the "Xm ago" column stays fresh on a hosted demo
const now = Date.now() / 1000;

// ---- small builders (keep the fixtures compact + internally consistent) ----

function mkCall(c: {
  step: number;
  tool_calls: string[];
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  recovered_calls: number;
}): TraceCall {
  return {
    model: "qwen2.5-coder:3b",
    cost_usd: 0,
    text: `{"name": "${c.tool_calls[0] ?? ""}", "arguments": {}}`,
    ...c,
  };
}

function res(
  instance_id: string,
  resolved: boolean,
  passed: number,
  failed: number,
  errors = 0,
): EvalResult {
  return {
    instance_id,
    resolved,
    exit_code: resolved ? 0 : 1,
    passed,
    failed,
    errors,
    duration_s: Math.round((0.8 + passed * 0.15) * 10) / 10,
    error: null,
  };
}

// ---- traces ---------------------------------------------------------------

const demoTrace: TraceData = {
  task_id: "demo",
  model: "qwen2.5-coder:3b",
  prompt_version: "p2",
  solved: true,
  stop_reason: "task_complete",
  steps: 4,
  totals: {
    prompt_tokens: 1802,
    completion_tokens: 84,
    total_tokens: 1886,
    cost_usd: 0,
    tool_calls: 4,
    recovered_tool_calls: 4,
    wall_time_s: 22.4,
  },
  calls: [
    { step: 1, tool_calls: ["list_files"], prompt_tokens: 401, completion_tokens: 14, latency_ms: 5120, recovered_calls: 1 },
    { step: 2, tool_calls: ["read_file"], prompt_tokens: 447, completion_tokens: 21, latency_ms: 6010, recovered_calls: 1 },
    { step: 3, tool_calls: ["edit_file"], prompt_tokens: 466, completion_tokens: 33, latency_ms: 6640, recovered_calls: 1 },
    { step: 4, tool_calls: ["run_tests"], prompt_tokens: 488, completion_tokens: 16, latency_ms: 4630, recovered_calls: 1 },
  ].map(mkCall),
};

const pylintTools = [
  "list_files", "read_file", "search_code", "read_file", "read_file", "edit_file",
  "run_tests", "read_file", "edit_file", "run_tests", "read_file", "run_tests",
];
const pylintTrace: TraceData = {
  task_id: "pylint-dev__pylint-6506",
  model: "qwen2.5-coder:3b",
  prompt_version: "p2",
  solved: false,
  stop_reason: "max_steps",
  steps: 12,
  totals: {
    prompt_tokens: 38532,
    completion_tokens: 486,
    total_tokens: 39018,
    cost_usd: 0,
    tool_calls: 12,
    recovered_tool_calls: 12,
    wall_time_s: 88.566,
  },
  calls: pylintTools.map((t, i) =>
    mkCall({
      step: i + 1,
      tool_calls: [t],
      prompt_tokens: 1180 + i * 96,
      completion_tokens: 12 + (i % 4) * 7,
      latency_ms: 6200 + (i % 5) * 880,
      recovered_calls: 1,
    }),
  ),
};

// ---- eval runs (a baseline → improved pair, so compare has a real delta) ---

const evalBaseline: EvalData = {
  run_id: "20260712-040215-baseline",
  label: "baseline",
  dataset: "princeton-nlp/SWE-bench_Lite",
  split: "test",
  created_at: now - 2100,
  resolve_rate: 0.25,
  resolved: 1,
  total: 4,
  results: [
    res("django__django-11099", true, 9, 0),
    res("pylint-dev__pylint-6506", false, 6, 2),
    res("sympy__sympy-20590", false, 4, 3),
    res("scikit-learn__scikit-learn-13496", false, 5, 4),
  ],
};

const evalImproved: EvalData = {
  run_id: "20260712-040210-ragbestofn",
  label: "rag+best-of-3",
  dataset: "princeton-nlp/SWE-bench_Lite",
  split: "test",
  created_at: now - 1200,
  resolve_rate: 0.75,
  resolved: 3,
  total: 4,
  results: [
    res("django__django-11099", true, 9, 0),
    res("pylint-dev__pylint-6506", true, 8, 0),
    res("sympy__sympy-20590", true, 7, 0),
    res("scikit-learn__scikit-learn-13496", false, 5, 4),
  ],
};

// ---- orchestrator best-of-N run -------------------------------------------

const orchRun: OrchData = {
  run_id: "orch-20260712-045614",
  n: 3,
  selected_solve_rate: 1,
  oracle_solve_rate: 1,
  requeues: 1,
  cancelled: 0,
  dead: [],
  units: [
    {
      unit_id: "demo",
      selected_aid: "orch-20260712-045614/demo/0",
      selected_solved: true,
      oracle_solved: true,
      tokens: 1420,
      attempts: [
        { aid: "orch-20260712-045614/demo/0", attempt_idx: 0, worker_id: "rescue", status: "done", solved: true, steps: 3, total_tokens: 438, wall_time_s: 0.3 },
        { aid: "orch-20260712-045614/demo/1", attempt_idx: 1, worker_id: "local-1", status: "done", solved: false, steps: 5, total_tokens: 512, wall_time_s: 0.5 },
        { aid: "orch-20260712-045614/demo/2", attempt_idx: 2, worker_id: "local-0", status: "done", solved: true, steps: 4, total_tokens: 470, wall_time_s: 0.4 },
      ],
    },
  ],
};

// ---- registry → derived views (mirrors store.list / .get / .aggregate) -----

interface MockEntry {
  id: string;
  created_at: number;
  kind: Kind;
  data: TraceData | EvalData | OrchData;
}

// newest-first, like RunStore._files() (sorted by mtime desc)
const entries: MockEntry[] = [
  { id: "orch-20260712-045614", created_at: now - 300, kind: "orch", data: orchRun },
  { id: "20260712-040210-ragbestofn", created_at: now - 1200, kind: "eval", data: evalImproved },
  { id: "20260712-040215-baseline", created_at: now - 2100, kind: "eval", data: evalBaseline },
  { id: "pylint6506-agent", created_at: now - 7200, kind: "trace", data: pylintTrace },
  { id: "demo-solve", created_at: now - 18000, kind: "trace", data: demoTrace },
];

function summarize(e: MockEntry): RunSummary {
  const base = { id: e.id, kind: e.kind, created_at: e.created_at, title: e.id };
  if (e.kind === "trace") {
    const d = e.data as TraceData;
    return {
      ...base,
      title: d.task_id,
      metrics: {
        model: d.model,
        solved: d.solved,
        stop_reason: d.stop_reason,
        steps: d.steps,
        total_tokens: d.totals.total_tokens,
        tool_calls: d.totals.tool_calls,
        recovered_tool_calls: d.totals.recovered_tool_calls,
        wall_time_s: d.totals.wall_time_s,
        cost_usd: d.totals.cost_usd,
      },
    };
  }
  if (e.kind === "eval") {
    const d = e.data as EvalData;
    return {
      ...base,
      title: d.label,
      metrics: {
        resolve_rate: d.resolve_rate,
        resolved: d.resolved,
        total: d.total,
        dataset: d.dataset,
      },
    };
  }
  const d = e.data as OrchData;
  return {
    ...base,
    title: d.run_id,
    metrics: {
      n: d.n,
      selected_solve_rate: d.selected_solve_rate,
      oracle_solve_rate: d.oracle_solve_rate,
      requeues: d.requeues,
      cancelled: d.cancelled,
      dead: d.dead.length,
      units: d.units.length,
    },
  };
}

export const mockRuns: RunSummary[] = entries.map(summarize);

export const mockDetails: Record<string, RunDetail> = Object.fromEntries(
  entries.map((e): [string, RunDetail] => [
    e.id,
    { id: e.id, kind: e.kind, created_at: e.created_at, data: e.data },
  ]),
);

export function mockRun(id: string): RunDetail {
  return mockDetails[id] ?? { id, kind: "unknown", created_at: Date.now() / 1000, data: {} };
}

const traceTotals = entries
  .filter((e) => e.kind === "trace")
  .map((e) => (e.data as TraceData).totals);
const toolCalls = traceTotals.reduce((s, t) => s + t.tool_calls, 0);
const recovered = traceTotals.reduce((s, t) => s + t.recovered_tool_calls, 0);

export const mockMetrics: Metrics = {
  runs: entries.length,
  traces: traceTotals.length,
  evals: entries.filter((e) => e.kind === "eval").length,
  orch: entries.filter((e) => e.kind === "orch").length,
  total_tokens: traceTotals.reduce((s, t) => s + t.total_tokens, 0),
  cost_usd: 0,
  tool_calls: toolCalls,
  recovered_tool_calls: recovered,
  recovered_call_rate: toolCalls ? Math.round((recovered / toolCalls) * 10000) / 10000 : 0,
};

// mirrors eval.regression.compare_runs so either picker ordering yields a correct diff
export function mockCompare(base: string, next: string): Record<string, unknown> {
  const a = mockDetails[base]?.data as EvalData | undefined;
  const b = mockDetails[next]?.data as EvalData | undefined;
  if (!a?.results || !b?.results) {
    return { base, new: next, base_rate: 0, new_rate: 0, delta: 0, common: 0,
      newly_resolved: [], newly_broken: [], only_in_base: [], only_in_new: [] };
  }
  const ra = new Map(a.results.map((r) => [r.instance_id, r.resolved]));
  const rb = new Map(b.results.map((r) => [r.instance_id, r.resolved]));
  const common = [...ra.keys()].filter((k) => rb.has(k)).sort();
  return {
    base: a.run_id,
    new: b.run_id,
    base_rate: a.resolve_rate,
    new_rate: b.resolve_rate,
    delta: b.resolve_rate - a.resolve_rate,
    common: common.length,
    newly_resolved: common.filter((k) => rb.get(k) && !ra.get(k)),
    newly_broken: common.filter((k) => ra.get(k) && !rb.get(k)),
    only_in_base: [...ra.keys()].filter((k) => !rb.has(k)).sort(),
    only_in_new: [...rb.keys()].filter((k) => !ra.has(k)).sort(),
  };
}
