"""Localization recall@k: does the retriever surface the files the gold patch edits?

`recall_curve` scores one query; `run_ab` builds/loads each instance's index once and scores
BM25 vs dense vs hybrid over it; `format_table` renders the headline comparison.
"""

from __future__ import annotations

from pathlib import Path

from codeagent.eval.patchutils import files_in_patch

DEFAULT_KS = (1, 5, 10, 20)


def recall_curve(index, query: str, gold_files, ks=DEFAULT_KS, method="hybrid") -> dict[int, float]:
    """Recall of gold files among the files covered by the top-k retrieved chunks."""
    gold = set(gold_files)
    if not gold:
        return {k: 0.0 for k in ks}
    chunks = index.search(query, k=max(ks), method=method)
    out: dict[int, float] = {}
    for k in ks:
        covered = {c.path for c in chunks[:k]}
        out[k] = sum(1 for g in gold if g in covered) / len(gold)
    return out


def run_ab(
    instance_ids,
    methods=("bm25", "dense", "hybrid"),
    ks=DEFAULT_KS,
    cache_root=".cache",
    split="test",
    log=print,
):
    """Build/load each instance's index once, score every method over it. Returns (means, rows)."""
    from codeagent.sandbox.repocache import RepoCache
    from codeagent.sandbox.swebench import get_instance

    embedder = None
    if any(m in ("dense", "hybrid") for m in methods):
        from codeagent.retrieval.dense import get_embedder

        log("loading embedder (bge-small; first run downloads the model) ...")
        embedder = get_embedder()
        log("embedder ready.")
    from codeagent.retrieval.index import RepoIndex

    cache = RepoCache()
    agg = {m: {k: [] for k in ks} for m in methods}
    rows = []
    for n, iid in enumerate(instance_ids, 1):
        inst = get_instance(iid, split=split)
        log(f"[{n}/{len(instance_ids)}] {iid}: checkout {inst.repo}@{inst.base_commit[:12]} ...")
        checkout = cache.checkout(inst.repo, inst.base_commit)
        gold = files_in_patch(inst.patch)
        idx_dir = (
            Path(cache_root) / "index" / f"{inst.repo.replace('/', '__')}@{inst.base_commit[:12]}"
        )
        log(f"[{n}/{len(instance_ids)}] {iid}: chunk + embed (cached after first build) ...")
        index = RepoIndex.build_or_load(checkout, idx_dir, embedder)
        row = {"instance": iid, "gold_files": gold, "n_chunks": len(index.chunks), "recall": {}}
        for m in methods:
            rc = recall_curve(index, inst.problem_statement, gold, ks, m)
            row["recall"][m] = rc
            for k in ks:
                agg[m][k].append(rc[k])
        rows.append(row)
        log(
            f"[{n}/{len(instance_ids)}] {iid}: {len(index.chunks)} chunks, {len(gold)} gold file(s) done"
        )
    means = {m: {k: (sum(v) / len(v) if v else 0.0) for k, v in agg[m].items()} for m in methods}
    return means, rows


def format_table(means, rows, ks=DEFAULT_KS, methods=("bm25", "dense", "hybrid")) -> str:
    out = [f"\nrecall@k over {len(rows)} instance(s)  (gold = files touched by the fix)", ""]
    head = "  method  " + "".join(f"  @{k:<4}" for k in ks)
    out.append(head)
    out.append("  " + "-" * (len(head) - 2))
    best_by_k = {k: max(means, key=lambda m: means[m][k]) for k in ks}
    for m in methods:
        cells = "".join(f"  {means[m][k]:.2f}{'*' if best_by_k[k] == m else ' '}" for k in ks)
        out.append(f"  {m:<7}{cells}")
    out.append("\n  (* = best at that k)")
    return "\n".join(out)
