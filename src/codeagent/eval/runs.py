"""Persisted eval-run records: per-instance results + resolve rate, JSON on disk."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from codeagent.eval.harness import InstanceResult


def new_run_id(label: str) -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{label}"


@dataclass
class EvalRun:
    run_id: str
    label: str  # "gold" | "empty" | a model/prompt tag
    dataset: str
    split: str
    created_at: float
    results: list[InstanceResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def resolved(self) -> int:
        return sum(1 for r in self.results if r.resolved)

    @property
    def resolve_rate(self) -> float:
        return self.resolved / self.total if self.total else 0.0

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "label": self.label,
            "dataset": self.dataset,
            "split": self.split,
            "created_at": self.created_at,
            "resolve_rate": round(self.resolve_rate, 4),
            "resolved": self.resolved,
            "total": self.total,
            "results": [asdict(r) for r in self.results],
        }

    def save(self, path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2) + "\n")

    @classmethod
    def from_dict(cls, d: dict) -> EvalRun:
        results = [InstanceResult(**r) for r in d["results"]]
        return cls(d["run_id"], d["label"], d["dataset"], d["split"], d["created_at"], results)

    @classmethod
    def load(cls, path) -> EvalRun:
        return cls.from_dict(json.loads(Path(path).read_text()))
