import type { ReactNode } from "react";

import { pct } from "../util";

export const Stat = ({ label, value }: { label: string; value: ReactNode }) => (
  <div className="stat">
    <div className="stat-v">{value}</div>
    <div className="stat-l">{label}</div>
  </div>
);

export const SolvedBadge = ({ solved }: { solved: boolean }) =>
  solved ? (
    <span className="badge big badge-ok">solved ✓</span>
  ) : (
    <span className="badge big badge-no">unsolved</span>
  );

export const ResolveBadge = ({ rate }: { rate: number }) => (
  <span className={`badge big ${rate >= 1 ? "badge-ok" : rate > 0 ? "badge-warn" : "badge-no"}`}>
    resolve {pct(rate)}
  </span>
);

export const KV = ({ k, children }: { k: string; children: ReactNode }) => (
  <div className="kv">
    <span>{k}</span>
    <b>{children}</b>
  </div>
);
