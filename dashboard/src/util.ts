export const pct = (x: number | undefined) => `${Math.round((x ?? 0) * 100)}%`;
export const num = (x: number | undefined) => (x ?? 0).toLocaleString();

export function ago(unixSec: number): string {
  const s = Math.max(0, Date.now() / 1000 - unixSec);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
