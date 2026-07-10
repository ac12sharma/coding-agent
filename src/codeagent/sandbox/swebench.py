"""Load SWE-bench Lite instances. Requires the optional ``[swebench]`` extra (datasets)."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass

DATASET = "princeton-nlp/SWE-bench_Lite"


@dataclass
class Instance:
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    hints_text: str
    test_patch: str
    patch: str  # the gold patch (used only by the eval harness, never shown to the agent)
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    environment_setup_commit: str
    version: str


def _require_datasets():
    try:
        import datasets  # noqa: F401
    except ImportError as e:  # pragma: no cover - import guard
        raise ImportError(
            "SWE-bench loading needs the optional dependency. Install with:\n"
            "    pip install -e '.[swebench]'"
        ) from e


def _to_list(v) -> list[str]:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return [v] if v else []
    return []


def load_lite(ids: list[str] | None = None, split: str = "test",
              limit: int | None = None) -> list[Instance]:
    _require_datasets()
    from datasets import load_dataset

    ds = load_dataset(DATASET, split=split)
    idset = set(ids) if ids else None
    out: list[Instance] = []
    for row in ds:
        if idset is not None and row["instance_id"] not in idset:
            continue
        out.append(
            Instance(
                instance_id=row["instance_id"],
                repo=row["repo"],
                base_commit=row["base_commit"],
                problem_statement=row["problem_statement"],
                hints_text=row.get("hints_text", "") or "",
                test_patch=row["test_patch"],
                patch=row["patch"],
                fail_to_pass=_to_list(row["FAIL_TO_PASS"]),
                pass_to_pass=_to_list(row["PASS_TO_PASS"]),
                environment_setup_commit=row.get("environment_setup_commit") or row["base_commit"],
                version=str(row.get("version", "")),
            )
        )
        if limit and idset is None and len(out) >= limit:
            break
    return out


def select_subset(n: int = 25, split: str = "test", seed: int = 0) -> list[str]:
    """Sample a reproducible dev subset of instance ids from the real dataset."""
    _require_datasets()
    from datasets import load_dataset

    ds = load_dataset(DATASET, split=split)
    ids = sorted(row["instance_id"] for row in ds)
    rng = random.Random(seed)
    return sorted(rng.sample(ids, min(n, len(ids))))
