from __future__ import annotations

import re

from codeagent.sandbox.models import TestSummary


def _count(output: str, *words: str) -> int:
    """Return the first ``<n> <word>`` count found for any of ``words`` (e.g. 'passed')."""
    for w in words:
        m = re.search(rf"(\d+)\s+{w}\b", output)
        if m:
            return int(m.group(1))
    return 0


def parse_pytest(output: str, exit_code: int) -> TestSummary:
    """Best-effort parse of a pytest run's textual summary line.

    Deliberately forgiving: the definitive pass/fail signal is the process exit code;
    the counts are for reporting. Per-test FAIL_TO_PASS matching arrives with the eval
    harness in Phase 2.
    """
    return TestSummary(
        passed=_count(output, "passed"),
        failed=_count(output, "failed"),
        errors=_count(output, "errors", "error"),
        skipped=_count(output, "skipped"),
        exit_code=exit_code,
        raw=output,
    )
