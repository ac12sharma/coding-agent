"""Compare two eval runs: resolve-rate delta + which instances newly resolved / newly broke."""

from __future__ import annotations

from codeagent.eval.runs import EvalRun


def compare_runs(base: EvalRun, new: EvalRun) -> dict:
    a = {r.instance_id: r.resolved for r in base.results}
    b = {r.instance_id: r.resolved for r in new.results}
    common = sorted(set(a) & set(b))
    return {
        "base": base.run_id,
        "new": new.run_id,
        "base_rate": base.resolve_rate,
        "new_rate": new.resolve_rate,
        "delta": new.resolve_rate - base.resolve_rate,
        "common": len(common),
        "newly_resolved": [i for i in common if b[i] and not a[i]],
        "newly_broken": [i for i in common if a[i] and not b[i]],
        "only_in_base": sorted(set(a) - set(b)),
        "only_in_new": sorted(set(b) - set(a)),
    }


def format_compare(c: dict) -> str:
    nr, nb = c["newly_resolved"], c["newly_broken"]
    return "\n".join(
        [
            f"\nregression:  {c['base']}  ->  {c['new']}",
            f"  resolve rate {c['base_rate']:.2f} -> {c['new_rate']:.2f}  (Δ {c['delta']:+.2f})   "
            f"{c['common']} shared instance(s)",
            f"  ✅ newly resolved ({len(nr)}): {', '.join(nr) or '—'}",
            f"  ❌ newly broken   ({len(nb)}): {', '.join(nb) or '—'}",
        ]
    )
