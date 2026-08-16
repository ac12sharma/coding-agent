import type { EvalData } from "../api";
import { KV, ResolveBadge } from "./bits";

export function EvalView({ d }: { d: EvalData }) {
  return (
    <>
      <div className="detail-head">
        <ResolveBadge rate={d.resolve_rate} />
        <KV k="label">{d.label}</KV>
        <KV k="dataset">
          <span className="mono">{d.dataset}</span>
        </KV>
        <KV k="resolved">
          {d.resolved} / {d.total}
        </KV>
      </div>

      <div className="panel">
        <h3>instances</h3>
        <table className="runs">
          <thead>
            <tr>
              <th>instance</th>
              <th>result</th>
              <th>tests</th>
              <th className="num">exit</th>
              <th className="num">time</th>
            </tr>
          </thead>
          <tbody>
            {d.results.map((r) => (
              <tr key={r.instance_id}>
                <td className="mono ellip">{r.instance_id}</td>
                <td>
                  {r.resolved ? (
                    <span className="badge badge-ok">resolved</span>
                  ) : r.error ? (
                    <span className="badge badge-err">error</span>
                  ) : (
                    <span className="badge badge-no">unresolved</span>
                  )}
                </td>
                <td className="mono">
                  {r.passed}p / {r.failed}f{r.errors ? ` / ${r.errors}e` : ""}
                </td>
                <td className="num mono">{r.exit_code}</td>
                <td className="num mono">{r.duration_s}s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
