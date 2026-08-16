import type { EvalData, OrchData, RunDetail, TraceData } from "../api";
import { EvalView } from "./EvalView";
import { OrchView } from "./OrchView";
import { TraceView } from "./TraceView";

export function RunDetailView({
  detail,
  onBack,
}: {
  detail: RunDetail | null;
  onBack: () => void;
}) {
  return (
    <section>
      <button className="back" onClick={onBack}>
        ← all runs
      </button>
      {!detail ? (
        <div className="loading">loading…</div>
      ) : (
        <>
          <div className="detail-title">
            <span className={`badge badge-${detail.kind}`}>{detail.kind}</span>
            <span className="mono">{detail.id}</span>
          </div>
          {detail.kind === "trace" && <TraceView d={detail.data as TraceData} />}
          {detail.kind === "eval" && <EvalView d={detail.data as EvalData} />}
          {detail.kind === "orch" && <OrchView d={detail.data as OrchData} />}
          {detail.kind === "unknown" && (
            <pre className="raw">{JSON.stringify(detail.data, null, 2)}</pre>
          )}
        </>
      )}
    </section>
  );
}
