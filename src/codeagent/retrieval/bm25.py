"""Own Okapi BM25 (no rank-bm25 dep) + a code-aware tokenizer that splits snake_case and
camelCase so `get_page`, `getPage`, and `HTTPError` all index as their component words."""

from __future__ import annotations

import math
import re

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z0-9]+|[A-Z]+")


def tokenize_code(text: str) -> list[str]:
    tokens: list[str] = []
    for word in _WORD_RE.findall(text):  # _WORD_RE already breaks on snake_case underscores
        for part in _CAMEL_RE.findall(word) or [word]:
            if len(part) > 1:
                tokens.append(part.lower())
    return tokens


class BM25:
    def __init__(self, corpus_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.N = len(corpus_tokens)
        self.doc_len = [len(d) for d in corpus_tokens]
        self.avgdl = (sum(self.doc_len) / self.N) if self.N else 0.0
        self.tf: list[dict[str, int]] = []
        df: dict[str, int] = {}
        for doc in corpus_tokens:
            counts: dict[str, int] = {}
            for t in doc:
                counts[t] = counts.get(t, 0) + 1
            self.tf.append(counts)
            for t in counts:
                df[t] = df.get(t, 0) + 1
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    def scores(self, query_tokens) -> list[float]:
        out = [0.0] * self.N
        for i, counts in enumerate(self.tf):
            dl = self.doc_len[i]
            denom_norm = (
                self.k1 * (1 - self.b + self.b * dl / self.avgdl) if self.avgdl else self.k1
            )
            s = 0.0
            for t in set(query_tokens):
                f = counts.get(t)
                if not f:
                    continue
                s += self.idf.get(t, 0.0) * (f * (self.k1 + 1)) / (f + denom_norm)
            out[i] = s
        return out

    def top_k(self, query_tokens, k: int) -> list[int]:
        scores = self.scores(query_tokens)
        return sorted(range(self.N), key=lambda i: -scores[i])[:k]
