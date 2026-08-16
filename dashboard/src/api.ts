// Typed client for the Flask dashboard API. Paths are relative so the Vite dev proxy (and the
// prod same-origin static serve) both just work.

export type Kind = "trace" | "eval" | "orch" | "unknown";

export interface RunSummary {
  id: string;
  kind: Kind;
  created_at: number;
  title: string;
  metrics: Record<string, unknown>;
}

export interface RunDetail {
  id: string;
  kind: Kind;
  created_at: number;
  data: TraceData | EvalData | OrchData | Record<string, unknown>;
}

export interface Metrics {
  runs: number;
  traces: number;
  evals: number;
  orch: number;
  total_tokens: number;
  cost_usd: number;
  tool_calls: number;
  recovered_tool_calls: number;
  recovered_call_rate: number;
}

export interface TraceCall {
  step: number;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  tool_calls: string[];
  cost_usd: number;
  recovered_calls: number;
  text: string;
}

export interface TraceData {
  task_id: string;
  model: string;
  prompt_version: string;
  solved: boolean;
  stop_reason: string;
  steps: number;
  totals: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    cost_usd: number;
    tool_calls: number;
    recovered_tool_calls: number;
    wall_time_s: number;
  };
  calls: TraceCall[];
}

export interface EvalResult {
  instance_id: string;
  resolved: boolean;
  exit_code: number;
  passed: number;
  failed: number;
  errors: number;
  duration_s: number;
  error: string | null;
}

export interface EvalData {
  run_id: string;
  label: string;
  dataset: string;
  split: string;
  created_at: number;
  resolve_rate: number;
  resolved: number;
  total: number;
  results: EvalResult[];
}

export interface OrchAttempt {
  aid: string;
  attempt_idx: number;
  worker_id: string;
  status: string;
  solved: boolean;
  steps?: number;
  total_tokens?: number;
  wall_time_s?: number;
  error?: string;
}

export interface OrchUnit {
  unit_id: string;
  attempts: OrchAttempt[];
  selected_aid: string | null;
  selected_solved: boolean;
  oracle_solved: boolean;
  tokens: number;
}

export interface OrchData {
  run_id: string;
  n: number;
  selected_solve_rate: number;
  oracle_solve_rate: number;
  requeues: number;
  cancelled: number;
  dead: string[];
  units: OrchUnit[];
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  runs: () => get<RunSummary[]>("/api/runs"),
  run: (id: string) => get<RunDetail>(`/api/runs/${id}`),
  metrics: () => get<Metrics>("/api/metrics"),
  compare: (base: string, next: string) =>
    get<Record<string, unknown>>(`/api/compare?base=${base}&new=${next}`),
};
