import { useEffect, useState } from "react";

import { api, type RunSummary } from "../api";
import { pct } from "../util";
import { Stat } from "./bits";

interface CompareResult {
  base: string;
  new: string;
  base_rate: number;
  new_rate: number;
  delta: number;
  common: number;
  newly_resolved: string[];
  newly_broken: string[];
  only_in_base: string[];
  only_in_new: string[];
}

const chips = (ids: string[], cls: string) =>
  ids.length ? (
    <div className="chips">
      {ids.map((i) => (
        <span key={i} className={`badge ${cls}`}>
          {i}
        </span>
      ))}
    </div>
  ) : (
    <p className="muted">—</p>
  );

export function CompareView({ runs, onBack }: { runs: RunSummary[]; onBack: () => void }) {
  const evals = runs.filter((r) => r.kind === "eval");
  const [base, setBase] = useState(evals[1]?.id ?? evals[0]?.id ?? "");
  const [next, setNext] = useState(evals[0]?.id ?? "");
  const [res, setRes] = useState<CompareResult | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const compare = () => {
    if (!base || !next) return;
    setRes(null);
    setErr(null);
    api
      .compare(base, next)
      .then((r) => setRes(r as unknown as CompareResult))
      .catch((e) => setErr(String(e)));
  };
  // auto-run once on mount so the view isn't empty
  useEffect(() => {
    compare();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (evals.length < 2)
    return (
      <section>
        <button className="back" onClick={onBack}>
          ← all runs
        </button>
        <div className="panel">
          <p className="muted">
            Need at least two eval runs to compare — run <code>codeagent eval run</code> a couple
            of times (e.g. <code>--patch gold</code> vs <code>--patch empty</code>).
          </p>
        </div>
      </section>
    );

  const opt = (r: RunSummary) => (
    <option key={r.id} value={r.id}>
      {r.title} · {r.id}
    </option>
  );

  return (
    <section>
      <button className="back" onClick={onBack}>
        ← all runs
      </button>
      <div className="detail-title">
        <span className="badge badge-eval">compare</span> regression between two eval runs
      </div>

      <div className="compare-pickers">
        <label>
          base
          <select value={base} onChange={(e) => setBase(e.target.value)}>
            {evals.map(opt)}
          </select>
        </label>
        <span className="arrow">→</span>
        <label>
          new
          <select value={next} onChange={(e) => setNext(e.target.value)}>
            {evals.map(opt)}
          </select>
        </label>
        <button className="cta" onClick={compare}>
          compare
        </button>
      </div>

      {err && <div className="banner error">{err}</div>}
      {res && (
        <>
          <div className="totals-row">
            <Stat label="base resolve" value={pct(res.base_rate)} />
            <Stat label="new resolve" value={pct(res.new_rate)} />
            <Stat
              label="Δ resolve rate"
              value={
                <span className={res.delta > 0 ? "ok" : res.delta < 0 ? "bad" : ""}>
                  {res.delta >= 0 ? "+" : ""}
                  {Math.round(res.delta * 100)}%
                </span>
              }
            />
          </div>
          <div className="compare-cols">
            <div className="panel">
              <h3 className="ok">✅ newly resolved ({res.newly_resolved.length})</h3>
              {chips(res.newly_resolved, "badge-ok")}
            </div>
            <div className="panel">
              <h3 className="bad">❌ newly broken ({res.newly_broken.length})</h3>
              {chips(res.newly_broken, "badge-err")}
            </div>
          </div>
          <p className="muted small">
            {res.common} shared instance(s)
            {res.only_in_new.length ? ` · ${res.only_in_new.length} only in new` : ""}
            {res.only_in_base.length ? ` · ${res.only_in_base.length} only in base` : ""}
          </p>
        </>
      )}
    </section>
  );
}
