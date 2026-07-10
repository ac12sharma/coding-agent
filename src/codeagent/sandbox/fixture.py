"""A tiny self-contained repo with one deliberately-failing test.

Used by both the ``sandbox demo`` CLI command and the unit tests so the sandbox contract
(run tests -> FAIL, apply patch -> PASS) has a single source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

_BUGGY = "def add(a, b):\n    return a - b\n"
_TEST = "from calculator import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
_FIX = (
    "--- a/calculator.py\n"
    "+++ b/calculator.py\n"
    "@@ -1,2 +1,2 @@\n"
    " def add(a, b):\n"
    "-    return a - b\n"
    "+    return a + b\n"
)


@dataclass
class DemoRepo:
    path: Path
    test_cmd: str
    fix_patch: str


def write_demo_repo(dest: Path) -> DemoRepo:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "calculator.py").write_text(_BUGGY)
    (dest / "test_calculator.py").write_text(_TEST)
    return DemoRepo(path=dest, test_cmd="python -m pytest -q", fix_patch=_FIX)
