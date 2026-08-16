"""Dense embeddings behind a pluggable Embedder protocol (same spirit as LLMClient).

`BGEEmbedder` is the local, $0 default (bge-small via sentence-transformers). `MockEmbedder`
is a deterministic hashing stand-in so retrieval logic is testable without the model download.
Queries get bge's recommended instruction prefix; passages don't (asymmetric retrieval).
"""

from __future__ import annotations

import hashlib
from typing import Protocol

import numpy as np

from codeagent.config import Config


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
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        ).astype("float32")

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


class FastEmbedEmbedder:
    """bge-small via fastembed/ONNX — ~200MB footprint, no torch. The $0/8GB-friendly default.

    Same model and query-prefix convention as BGEEmbedder, so recall numbers are comparable.
    """

    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5"):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(model_name=model_name)
        self.dim = 384  # bge-small-en-v1.5

    def _embed(self, texts: list[str]) -> np.ndarray:
        vecs = np.asarray(list(self.model.embed(texts)), dtype="float32")
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vecs / norms

    def embed_passages(self, texts):
        return self._embed(list(texts))

    def embed_queries(self, texts):
        return self._embed([self.QUERY_PREFIX + t for t in texts])


def get_embedder(config: Config | None = None) -> Embedder:
    cfg = config or Config.load(dotenv=None)
    if cfg.embedder_backend == "fastembed":
        return FastEmbedEmbedder(cfg.embed_model)
    if cfg.embedder_backend in ("sentence-transformers", "st", "bge"):
        return BGEEmbedder(cfg.embed_model)
    raise ValueError(
        f"unknown embedder_backend {cfg.embedder_backend!r} (fastembed | sentence-transformers)"
    )
