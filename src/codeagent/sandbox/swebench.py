"""SWE-bench Lite instances.

`fetch_lite` downloads the dataset ONCE (needs the optional ``datasets`` dep + network) and
serializes it to a local JSON cache; everything else (`load_lite`, `get_instance`,
`select_subset`) reads the cache and works fully offline.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

DATASET = "princeton-nlp/SWE-bench_Lite"
CACHE_DIR = Path(".cache/swebench")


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


def _to_list(v) -> list[str]:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return [v] if v else []
    return []


def instance_from_row(row: dict) -> Instance:
    """Map one raw dataset row (or cached dict) to an Instance. Pure — unit-testable."""
    return Instance(
        instance_id=row["instance_id"],
        repo=row["repo"],
        base_commit=row["base_commit"],
        problem_statement=row["problem_statement"],
        hints_text=row.get("hints_text", "") or "",
        test_patch=row["test_patch"],
        patch=row["patch"],
        fail_to_pass=_to_list(row.get("fail_to_pass", row.get("FAIL_TO_PASS"))),
        pass_to_pass=_to_list(row.get("pass_to_pass", row.get("PASS_TO_PASS"))),
        environment_setup_commit=row.get("environment_setup_commit") or row["base_commit"],
        version=str(row.get("version", "")),
    )


def _cache_file(split: str) -> Path:
    return CACHE_DIR / f"lite_{split}.json"


def fetch_lite(split: str = "test") -> int:
    """Download the dataset and write the local cache. The ONE networked entry point."""
    try:
        from datasets import load_dataset
    except ImportError as e:  # pragma: no cover - import guard
        raise ImportError(
            "fetching SWE-bench needs the optional dependency: pip install -e '.[swebench]'"
        ) from e
    ds = load_dataset(DATASET, split=split)
    rows = [asdict(instance_from_row(row)) for row in ds]
    _cache_file(split).parent.mkdir(parents=True, exist_ok=True)
    _cache_file(split).write_text(json.dumps(rows, indent=1) + "\n")
    return len(rows)


def load_lite(ids: list[str] | None = None, split: str = "test",
              limit: int | None = None) -> list[Instance]:
    """Load instances from the local cache (offline). Run `codeagent bench fetch` first."""
    f = _cache_file(split)
    if not f.exists():
        raise FileNotFoundError(
            f"{f} not found — download the dataset once with: codeagent bench fetch"
            + (f" --split {split}" if split != "test" else ""))
    rows = json.loads(f.read_text())
    idset = set(ids) if ids else None
    out = []
    for row in rows:
        if idset is not None and row["instance_id"] not in idset:
            continue
        out.append(instance_from_row(row))
        if limit and idset is None and len(out) >= limit:
            break
    return out


def get_instance(instance_id: str, split: str = "test") -> Instance:
    matches = load_lite(ids=[instance_id], split=split)
    if not matches:
        raise KeyError(f"instance {instance_id!r} not in {DATASET}[{split}]")
    return matches[0]


def select_subset(n: int = 25, split: str = "test", seed: int = 0,
                  repos: list[str] | None = None) -> list[str]:
    """Reproducibly sample a dev subset, restricted to repos we have env specs for
    (pass repos=[] to sample across all of Lite)."""
    if repos is None:
        from codeagent.sandbox.envs import supported_repos

        repos = supported_repos()
    pool = sorted(
        i.instance_id for i in load_lite(split=split) if not repos or i.repo in repos)
    rng = random.Random(seed)
    return sorted(rng.sample(pool, min(n, len(pool))))
