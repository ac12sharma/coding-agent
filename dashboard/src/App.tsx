import { useEffect, useState } from "react";

import { api, type Metrics, type RunDetail, type RunSummary } from "./api";
import { MetricTiles } from "./components/MetricTiles";
import { RunDetailView } from "./components/RunDetail";
import { RunsList } from "./components/RunsList";

export default function App() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.runs(), api.metrics()])
      .then(([r, m]) => {
        setRuns(r);
        setMetrics(m);
      })
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    setDetail(null);
    api.run(selected).then(setDetail).catch((e) => setError(String(e)));
  }, [selected]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand" onClick={() => setSelected(null)}>
          <span className="logo">◆</span> codeagent <span className="sub">dashboard</span>
        </div>
        <div className="topbar-meta">local · $0 · qwen2.5-coder:3b</div>
      </header>

      {error && (
        <div className="banner error">
          API unreachable ({error}) — is <code>codeagent serve</code> running on :8000?
        </div>
      )}

      <main className="content">
        {!selected ? (
          <>
            {metrics && <MetricTiles m={metrics} />}
            {runs ? (
              <RunsList runs={runs} onSelect={setSelected} />
            ) : (
              !error && <div className="loading">loading…</div>
            )}
          </>
        ) : (
          <RunDetailView detail={detail} onBack={() => setSelected(null)} />
        )}
      </main>

      <footer className="foot">
        traces · eval runs · best-of-N — read from <code>runs/</code> via the Flask API
      </footer>
    </div>
  );
}
