"""Slice C tests: resolve detection (gold resolves, empty doesn't, bad patch = error),
run-record round-trip, and regression compare — all via LocalRunner, no Docker."""

from codeagent.eval.harness import InstanceResult, evaluate_patch
from codeagent.eval.regression import compare_runs
from codeagent.eval.runs import EvalRun, new_run_id
from codeagent.sandbox.runner import LocalRunner

_STATS = (
    "def mean(values):\n    return sum(values) / len(values)\n\n\n"
    "def median(values):\n    s = sorted(values)\n    n = len(values)\n    mid = n // 2\n"
    "    if n % 2 == 0:\n        return (s[mid] + s[mid + 1]) / 2\n    return s[mid]\n"
)
_TESTS = (
    "from mathkit.stats import mean, median\n\n\n"
    "def test_mean():\n    assert mean([2, 4]) == 3\n\n\n"
    "def test_median_even():\n    assert median([1, 2, 3, 4]) == 2.5\n"
)
_GOLD = (
    "--- a/mathkit/stats.py\n+++ b/mathkit/stats.py\n@@ -7,5 +7,5 @@ def median(values):\n"
    "     n = len(values)\n     mid = n // 2\n     if n % 2 == 0:\n"
    "-        return (s[mid] + s[mid + 1]) / 2\n+        return (s[mid - 1] + s[mid]) / 2\n"
    "     return s[mid]\n"
)


def _fixture(tmp_path):
    (tmp_path / "mathkit").mkdir()
    (tmp_path / "mathkit" / "__init__.py").write_text("")
    (tmp_path / "mathkit" / "stats.py").write_text(_STATS)
    (tmp_path / "test_stats.py").write_text(_TESTS)
    return tmp_path


def _eval(repo, patch):
    return evaluate_patch(
        instance_id="demo-median",
        repo_dir=repo,
        patch=patch,
        test_patch="",
        test_cmd_template="python -m pytest -q {tests}",
        fail_to_pass=["test_stats.py::test_median_even"],
        pass_to_pass=["test_stats.py::test_mean"],
        runner=LocalRunner(),
    )


def test_gold_patch_resolves(tmp_path):
    r = _eval(_fixture(tmp_path), _GOLD)
    assert r.resolved and r.exit_code == 0 and r.failed == 0


def test_empty_patch_does_not_resolve(tmp_path):
    r = _eval(_fixture(tmp_path), "")
    assert not r.resolved and r.failed >= 1  # the FAIL_TO_PASS test still fails


def test_unapplyable_patch_is_error_not_crash(tmp_path):
    r = _eval(_fixture(tmp_path), "--- a/nope.py\n+++ b/nope.py\n@@ -1 +1 @@\n-x\n+y\n")
    assert not r.resolved and r.error


def test_run_record_roundtrip(tmp_path):
    results = [InstanceResult("a", True, 0), InstanceResult("b", False, 1, failed=1)]
    run = EvalRun(new_run_id("gold"), "gold", "SWE-bench_Lite", "test", 123.0, results)
    assert run.resolve_rate == 0.5
    p = tmp_path / "run.json"
    run.save(p)
    loaded = EvalRun.load(p)
    assert loaded.resolve_rate == 0.5
    assert loaded.results[0].instance_id == "a" and loaded.results[0].resolved


def test_regression_compare_finds_newly_resolved_and_broken():
    base = EvalRun(
        "r1",
        "m1",
        "d",
        "test",
        1.0,
        [InstanceResult("a", False, 1), InstanceResult("b", True, 0), InstanceResult("c", True, 0)],
    )
    new = EvalRun(
        "r2",
        "m2",
        "d",
        "test",
        2.0,
        [InstanceResult("a", True, 0), InstanceResult("b", False, 1), InstanceResult("c", True, 0)],
    )
    c = compare_runs(base, new)
    assert c["newly_resolved"] == ["a"]
    assert c["newly_broken"] == ["b"]
    assert abs(c["delta"]) < 1e-9  # 2/3 -> 2/3, no net change
