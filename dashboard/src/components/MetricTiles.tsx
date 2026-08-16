import type { Metrics } from "../api";
import { num, pct } from "../util";

export function MetricTiles({ m }: { m: Metrics }) {
  const tiles = [
    { label: "runs", value: m.runs, sub: `${m.traces} traces · ${m.evals} evals · ${m.orch} orch` },
    { label: "total tokens", value: num(m.total_tokens), sub: `$${m.cost_usd.toFixed(2)} · local = free` },
    { label: "tool calls", value: num(m.tool_calls), sub: `${m.recovered_tool_calls} recovered` },
    {
      label: "recovered-call rate",
      value: pct(m.recovered_call_rate),
      sub: "text-channel calls rescued",
      accent: true,
    },
  ];
  return (
    <section className="tiles">
      {tiles.map((t) => (
        <div key={t.label} className={`tile${t.accent ? " tile-accent" : ""}`}>
          <div className="tile-value">{t.value}</div>
          <div className="tile-label">{t.label}</div>
          <div className="tile-sub">{t.sub}</div>
        </div>
      ))}
    </section>
  );
}
