import { useEffect, useState } from "react";

import { api, demoMode, type Metrics, type RunDetail, type RunSummary } from "./api";
import { CompareView } from "./components/CompareView";
import { MetricTiles } from "./components/MetricTiles";
import { RunDetailView } from "./components/RunDetail";
import { RunsList } from "./components/RunsList";

type View = { t: "overview" } | { t: "detail"; id: string } | { t: "compare" };

export default function App() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [view, setView] = useState<View>({ t: "overview" });
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [demo, setDemo] = useState(demoMode.active());

  useEffect(() => demoMode.subscribe(setDemo), []);

  useEffect(() => {
    Promise.all([api.runs(), api.metrics()])
      .then(([r, m]) => {
        setRuns(r);
        setMetrics(m);
      })
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (view.t !== "detail") {
      setDetail(null);
      return;
    }
    setDetail(null);
    api
      .run(view.id)
      .then(setDetail)
      .catch((e) => setError(String(e)));
  }, [view]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand" onClick={() => setView({ t: "overview" })}>
          <span className="logo">◆</span> codeagent <span className="sub">dashboard</span>
        </div>
        <nav className="nav">
          <button className={view.t === "overview" ? "on" : ""} onClick={() => setView({ t: "overview" })}>
            overview
          </button>
          <button className={view.t === "compare" ? "on" : ""} onClick={() => setView({ t: "compare" })}>
            compare
          </button>
          {demo && (
            <span className="demo-pill" title="Backend unreachable — showing bundled sample data">
              <span className="demo-dot" /> Demo Mode
            </span>
          )}
          <span className="topbar-meta">local · $0 · qwen2.5-coder:3b</span>
        </nav>
      </header>

      {error && !demo && (
        <div className="banner error">
          API unreachable ({error}) — is <code>codeagent serve</code> running on :8000?
        </div>
      )}

      <main className="content">
        {view.t === "overview" && (
          <>
            {metrics && <MetricTiles m={metrics} />}
            {runs ? (
              <RunsList runs={runs} onSelect={(id) => setView({ t: "detail", id })} />
            ) : (
              !error && <div className="loading">loading…</div>
            )}
          </>
        )}
        {view.t === "compare" && runs && (
          <CompareView runs={runs} onBack={() => setView({ t: "overview" })} />
        )}
        {view.t === "detail" && (
          <RunDetailView detail={detail} onBack={() => setView({ t: "overview" })} />
        )}
      </main>

      <footer className="foot">
        traces · eval runs · best-of-N — read from <code>runs/</code> via the Flask API
      </footer>
    </div>
  );
}
