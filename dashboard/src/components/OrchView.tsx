import type { OrchData } from "../api";
import { num, pct } from "../util";
import { KV } from "./bits";

export function OrchView({ d }: { d: OrchData }) {
  return (
    <>
      <div className="detail-head">
        <span className="badge big badge-orch">best-of-{d.n}</span>
        <KV k="selected">
          <span className="ok">{pct(d.selected_solve_rate)}</span>
        </KV>
        <KV k="oracle (any)">{pct(d.oracle_solve_rate)}</KV>
        <KV k="requeues">{d.requeues}</KV>
        <KV k="cancelled">{d.cancelled}</KV>
        <KV k="dead">{d.dead.length}</KV>
      </div>

      {d.units.map((u) => (
        <div className="panel" key={u.unit_id}>
          <h3 className="mono">
            {u.unit_id}{" "}
            <span className="muted">
              · {num(u.tokens)} tok · oracle {u.oracle_solved ? "✓" : "✗"}
            </span>
          </h3>
          <table className="runs">
            <thead>
              <tr>
                <th />
                <th className="num">#</th>
                <th>worker</th>
                <th>status</th>
                <th>solved</th>
                <th className="num">steps</th>
                <th className="num">tokens</th>
              </tr>
            </thead>
            <tbody>
              {u.attempts.map((a) => (
                <tr key={a.aid} className={a.aid === u.selected_aid ? "selected-row" : ""}>
                  <td className="pick">{a.aid === u.selected_aid ? "»" : ""}</td>
                  <td className="num">{a.attempt_idx}</td>
                  <td className="mono">{a.worker_id}</td>
                  <td>{a.status}</td>
                  <td>
                    {a.solved ? (
                      <span className="badge badge-ok">solved</span>
                    ) : (
                      <span className="badge badge-no">no</span>
                    )}
                  </td>
                  <td className="num mono">{a.steps ?? "—"}</td>
                  <td className="num mono">{a.total_tokens != null ? num(a.total_tokens) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </>
  );
}
