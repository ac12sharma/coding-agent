"""Reciprocal Rank Fusion — combine BM25 and dense rankings without tuning score scales."""

from __future__ import annotations


def rrf(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Fuse ranked index lists. Each list is doc indices best-first. Returns (idx, score) desc.

    RRF adds 1/(k+rank) per list, so a doc ranked highly by *both* retrievers beats one that
    only one retriever loves — robust to BM25 and cosine living on different scales.
    """
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking):
            idx = int(idx)
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda kv: -kv[1])
