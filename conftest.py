"""Test-time safety net for the src/ layout.

If the editable install is healthy this does nothing. If it isn't (e.g. a flaky
setuptools .pth on a bleeding-edge Python), fall back to putting src/ on the path so
`pytest` still runs.
"""

import sys
from pathlib import Path

try:
    import codeagent  # noqa: F401
except ModuleNotFoundError:
    src = Path(__file__).parent / "src"
    if src.is_dir():
        sys.path.insert(0, str(src))
