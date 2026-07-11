"""RepoIndex: chunk a checkout, build BM25 + dense, expose bm25/dense/hybrid search, cache by
repo@sha so the three retrievers (and re-runs) share one build."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from codeagent.retrieval.bm25 import BM25, tokenize_code
from codeagent.retrieval.chunker import Chunk, chunk_repo
from codeagent.retrieval.hybrid import rrf

METHODS = ("bm25", "dense", "hybrid")


class RepoIndex:
    def __init__(self, chunks, bm25, embeddings, embedder):
        self.chunks = chunks
        self.bm25 = bm25
        self.embeddings = embeddings  # (N, dim) float32 normalized, or None
        self.embedder = embedder

    @classmethod
    def build(cls, root, embedder=None, chunks=None) -> "RepoIndex":
        chunks = chunks if chunks is not None else chunk_repo(root)
        bm25 = BM25([tokenize_code(c.text) for c in chunks])
        embeddings = None
        if embedder is not None and chunks:
            embeddings = embedder.embed_passages([c.text for c in chunks])
        return cls(chunks, bm25, embeddings, embedder)

    def _rank_bm25(self, query, k):
        return self.bm25.top_k(tokenize_code(query), k)

    def _rank_dense(self, query, k):
        if self.embeddings is None or self.embedder is None:
            return []
        q = self.embedder.embed_queries([query])[0]
        sims = self.embeddings @ q
        return [int(i) for i in np.argsort(-sims)[:k]]

    def search(self, query, k=10, method="hybrid", pool=50) -> list[Chunk]:
        if method == "bm25":
            idxs = self._rank_bm25(query, k)
        elif method == "dense":
            idxs = self._rank_dense(query, k)
        elif method == "hybrid":
            fused = rrf([self._rank_bm25(query, pool), self._rank_dense(query, pool)])
            idxs = [i for i, _ in fused[:k]]
        else:
            raise ValueError(f"unknown method {method!r} (expected one of {METHODS})")
        return [self.chunks[i] for i in idxs]

    # --- caching ---
    def save(self, cache_dir) -> None:
        d = Path(cache_dir)
        d.mkdir(parents=True, exist_ok=True)
        (d / "chunks.json").write_text(json.dumps([asdict(c) for c in self.chunks]))
        if self.embeddings is not None:
            np.save(d / "embeddings.npy", self.embeddings)

    @classmethod
    def load(cls, cache_dir, embedder=None) -> "RepoIndex":
        d = Path(cache_dir)
        chunks = [Chunk(**c) for c in json.loads((d / "chunks.json").read_text())]
        emb_file = d / "embeddings.npy"
        embeddings = np.load(emb_file) if emb_file.exists() else None
        bm25 = BM25([tokenize_code(c.text) for c in chunks])
        return cls(chunks, bm25, embeddings, embedder)

    @classmethod
    def build_or_load(cls, root, cache_dir, embedder=None) -> "RepoIndex":
        d = Path(cache_dir)
        if (d / "chunks.json").exists():
            idx = cls.load(d, embedder)
            if embedder is not None and idx.embeddings is None and idx.chunks:
                idx.embeddings = embedder.embed_passages([c.text for c in idx.chunks])
                idx.save(d)  # backfill embeddings for a bm25-only cache
            return idx
        idx = cls.build(root, embedder)
        idx.save(d)
        return idx
