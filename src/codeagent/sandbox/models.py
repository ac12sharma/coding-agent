from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ExecResult:
    """Result of running a single command in a sandbox."""

    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@dataclass
class TestSummary:
    """Parsed outcome of a test run."""

    passed: int
    failed: int
    errors: int
    skipped: int
    exit_code: int
    raw: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and self.failed == 0 and self.errors == 0

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.errors + self.skipped

    def summary_line(self) -> str:
        return (
            f"{self.passed} passed, {self.failed} failed, "
            f"{self.errors} errors, {self.skipped} skipped (exit {self.exit_code})"
        )
