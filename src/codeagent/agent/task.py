"""Task definition + a self-contained demo task (a real off-by-one bug) that runs at $0 with no
Docker and no dataset download. `demo_solution_script` is the scripted 'correct' solve used by
`solve --mock` and the loop test."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from codeagent.models.llm import LLMResponse, ToolCall

_STATS = """\
def mean(values):
    return sum(values) / len(values)


def median(values):
    s = sorted(values)
    n = len(values)
    mid = n // 2
    if n % 2 == 0:
        return (s[mid] + s[mid + 1]) / 2
    return s[mid]
"""

_TEST = """\
from mathkit.stats import mean, median


def test_mean():
    assert mean([2, 4]) == 3


def test_median_odd():
    assert median([1, 2, 3]) == 2


def test_median_even():
    assert median([1, 2, 3, 4]) == 2.5
"""

_PROBLEM = (
    "median() in mathkit/stats.py returns the wrong value for even-length inputs. "
    "For example median([1, 2, 3, 4]) should be 2.5 but returns 3.5, so test_median_even fails. "
    "Find and fix the bug so all tests pass."
)

_BUG_LINE = "        return (s[mid] + s[mid + 1]) / 2"
_FIX_LINE = "        return (s[mid - 1] + s[mid]) / 2"


@dataclass
class Task:
    task_id: str
    problem: str
    test_cmd: str
    files: dict[str, str] | None = None  # synthetic tasks
    repo_dir: Path | None = None  # real repos (Phase 2+)
    image: str | None = None  # per-instance sandbox image (DockerRunner)


def files_from_test_ids(test_ids) -> list[str]:
    """Dedup file paths from pytest node ids ('tests/x.py::test_y' -> 'tests/x.py').

    Used for the agent's *feedback* channel in the oracle-files demo config: the agent may run
    the F2P test FILES (which exist pre-test_patch), never the gold test_patch content itself.
    The harness verdict afterwards is unaffected — it always applies the gold test_patch.
    """
    seen: set[str] = set()
    out: list[str] = []
    for tid in test_ids:
        path = tid.split("::", 1)[0]
        if path not in seen:
            seen.add(path)
            out.append(path)
    return out


def demo_task() -> Task:
    return Task(
        task_id="demo-median",
        problem=_PROBLEM,
        test_cmd="python -m pytest -q",
        files={
            "mathkit/__init__.py": "",
            "mathkit/stats.py": _STATS,
            "test_stats.py": _TEST,
        },
    )


def demo_solution_script() -> list[LLMResponse]:
    return [
        LLMResponse(
            "Looking at the failing function.",
            [ToolCall("read_file", {"path": "mathkit/stats.py"})],
            140,
            20,
            3.0,
            "mock",
        ),
        LLMResponse(
            "Fixing the even-length off-by-one.",
            [
                ToolCall(
                    "edit", {"path": "mathkit/stats.py", "old_str": _BUG_LINE, "new_str": _FIX_LINE}
                )
            ],
            150,
            30,
            3.0,
            "mock",
        ),
        LLMResponse("Verifying.", [ToolCall("run_tests", {})], 90, 8, 3.0, "mock"),
        LLMResponse(
            "Done.", [ToolCall("finish", {"notes": "fixed median even case"})], 80, 6, 3.0, "mock"
        ),
    ]
