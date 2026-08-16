import shutil

import pytest

from codeagent.sandbox.fixture import write_demo_repo
from codeagent.sandbox.parse import parse_pytest
from codeagent.sandbox.runner import LocalRunner


def test_parse_pytest_failed():
    s = parse_pytest("= 1 failed, 2 passed in 0.03s =", 1)
    assert s.passed == 2
    assert s.failed == 1
    assert not s.ok


def test_parse_pytest_passed():
    s = parse_pytest("= 3 passed in 0.01s =", 0)
    assert s.passed == 3
    assert s.ok


def test_parse_pytest_errors():
    s = parse_pytest("= 1 error in 0.01s =", 2)
    assert s.errors == 1
    assert not s.ok


def test_local_runner_fail_then_fix(tmp_path):
    demo = write_demo_repo(tmp_path / "repo")
    runner = LocalRunner()
    _, before = runner.run_tests(repo_dir=demo.path, test_cmd=demo.test_cmd)
    assert not before.ok
    assert before.failed == 1
    _, after = runner.run_tests(repo_dir=demo.path, test_cmd=demo.test_cmd, patch=demo.fix_patch)
    assert after.ok
    assert after.passed == 1


def _docker_up() -> bool:
    if shutil.which("docker") is None:
        return False
    import subprocess

    return (
        subprocess.run(
            ["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
        == 0
    )


@pytest.mark.skipif(not _docker_up(), reason="docker daemon not available")
def test_docker_runner_smoke(tmp_path):
    from codeagent.sandbox.runner import DockerRunner

    demo = write_demo_repo(tmp_path / "repo")
    _, after = DockerRunner().run_tests(
        repo_dir=demo.path, test_cmd=demo.test_cmd, patch=demo.fix_patch
    )
    assert after.ok
