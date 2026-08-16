import type { RunSummary } from "../api";
import { ago, num, pct } from "../util";

function result(r: RunSummary) {
  const m = r.metrics as Record<string, number | boolean>;
  if (r.kind === "trace")
    return m.solved ? (
      <span className="badge badge-ok">solved</span>
    ) : (
      <span className="badge badge-no">unsolved</span>
    );
  if (r.kind === "eval") return <span className="mono">resolve {pct(m.resolve_rate as number)}</span>;
  if (r.kind === "orch")
    return (
      <span className="mono">
        sel {pct(m.selected_solve_rate as number)} · oracle {pct(m.oracle_solve_rate as number)}
      </span>
    );
  return <span className="muted">—</span>;
}

function tokens(r: RunSummary) {
  const t = (r.metrics as Record<string, number>).total_tokens;
  return t != null ? num(t) : "—";
}

export function RunsList({
  runs,
  onSelect,
}: {
  runs: RunSummary[];
  onSelect: (id: string) => void;
}) {
  return (
    <section className="panel">
      <h2>runs</h2>
      <table className="runs">
        <thead>
          <tr>
            <th>kind</th>
            <th>title</th>
            <th>result</th>
            <th className="num">tokens</th>
            <th>when</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} onClick={() => onSelect(r.id)}>
              <td>
                <span className={`badge badge-${r.kind}`}>{r.kind}</span>
              </td>
              <td className="mono ellip">{r.title}</td>
              <td>{result(r)}</td>
              <td className="num mono">{tokens(r)}</td>
              <td className="when">{ago(r.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
