import type { TraceData } from "../api";
import { num } from "../util";
import { KV, SolvedBadge, Stat } from "./bits";

export function TraceView({ d }: { d: TraceData }) {
  const maxTok = Math.max(1, ...d.calls.map((c) => c.prompt_tokens + c.completion_tokens));
  return (
    <>
      <div className="detail-head">
        <SolvedBadge solved={d.solved} />
        <KV k="model">
          <span className="mono">{d.model}</span>
        </KV>
        <KV k="prompt">{d.prompt_version}</KV>
        <KV k="stop">{d.stop_reason}</KV>
        <KV k="steps">{d.steps}</KV>
        <KV k="wall">{d.totals.wall_time_s}s</KV>
      </div>

      <div className="totals-row">
        <Stat
          label="tokens in / out"
          value={`${num(d.totals.prompt_tokens)} / ${num(d.totals.completion_tokens)}`}
        />
        <Stat
          label="tool calls"
          value={`${d.totals.tool_calls} · ${d.totals.recovered_tool_calls} recovered`}
        />
        <Stat label="cost" value={`$${d.totals.cost_usd.toFixed(4)}`} />
      </div>

      <div className="panel">
        <h3>step timeline</h3>
        <div className="steps">
          {d.calls.map((c) => {
            const tok = c.prompt_tokens + c.completion_tokens;
            return (
              <div className="step" key={c.step}>
                <div className="step-n">#{c.step}</div>
                <div className="step-tools">
                  {c.tool_calls.length ? (
                    c.tool_calls.map((t, i) => (
                      <span className="badge badge-tool" key={i}>
                        {t}
                      </span>
                    ))
                  ) : (
                    <span className="muted">no tool</span>
                  )}
                  {c.recovered_calls > 0 && (
                    <span className="badge badge-recovered" title="recovered from the text channel">
                      ⟲ recovered
                    </span>
                  )}
                </div>
                <div className="step-bar">
                  <div className="bar" style={{ width: `${(tok / maxTok) * 100}%` }} />
                </div>
                <div className="step-tok mono">{num(tok)}</div>
                <div className="step-lat mono">{Math.round(c.latency_ms)}ms</div>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}
