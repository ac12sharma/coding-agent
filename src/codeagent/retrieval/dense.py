"""Dense embeddings behind a pluggable Embedder protocol (same spirit as LLMClient).

`BGEEmbedder` is the local, $0 default (bge-small via sentence-transformers). `MockEmbedder`
is a deterministic hashing stand-in so retrieval logic is testable without the model download.
Queries get bge's recommended instruction prefix; passages don't (asymmetric retrieval).
"""

from __future__ import annotations

import hashlib
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    dim: int

    def embed_passages(self, texts: list[str]) -> np.ndarray: ...
    def embed_queries(self, texts: list[str]) -> np.ndarray: ...


class BGEEmbedder:
    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", batch_size: int = 32):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.batch_size = batch_size
        self.dim = self.model.get_sentence_embedding_dimension()

    def _encode(self, texts: list[str]) -> np.ndarray:
        return self.model.encode(
            texts, batch_size=self.batch_size, normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False).astype("float32")

    def embed_passages(self, texts):
        return self._encode(list(texts))

    def embed_queries(self, texts):
        return self._encode([self.QUERY_PREFIX + t for t in texts])


class MockEmbedder:
    """Deterministic bag-of-tokens hashing embedder for tests — shared tokens raise cosine."""

    def __init__(self, dim: int = 64):
        self.dim = dim

    def _bucket(self, tok: str) -> int:
        return int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "little") % self.dim

    def _encode(self, texts: list[str]) -> np.ndarray:
        from codeagent.retrieval.bm25 import tokenize_code

        vecs = np.zeros((len(texts), self.dim), dtype="float32")
        for i, t in enumerate(texts):
            for tok in tokenize_code(t):
                vecs[i, self._bucket(tok)] += 1.0
            norm = np.linalg.norm(vecs[i])
            if norm:
                vecs[i] /= norm
        return vecs

    def embed_passages(self, texts):
        return self._encode(list(texts))

    def embed_queries(self, texts):
        return self._encode(list(texts))
