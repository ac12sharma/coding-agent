"""Glue for running the agent on real instances: workspace copies, oracle-files helper."""

import subprocess

from codeagent.agent.task import files_from_test_ids
from codeagent.agent.workspace import Workspace


def test_files_from_test_ids_dedups_node_ids():
    ids = [
        "tests/config/test_config.py::test_a",
        "tests/config/test_config.py::test_b",
        "tests/other/test_x.py::test_c",
    ]
    assert files_from_test_ids(ids) == ["tests/config/test_config.py", "tests/other/test_x.py"]


def test_workspace_from_repo_copies_and_diffs(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("x = 1\n")
    subprocess.run(["git", "init", "-q"], cwd=src, check=True)  # simulate a cache checkout

    ws = Workspace.from_repo(src)
    assert ws.root != src
    assert (ws.root / "a.py").read_text() == "x = 1\n"
    assert not (ws.root / ".git" / "worktrees").exists()  # fresh init, not the source's git

    ws.edit("a.py", "x = 1", "x = 2")
    assert "-x = 1" in ws.diff() and "+x = 2" in ws.diff()
    assert (src / "a.py").read_text() == "x = 1\n"  # source checkout untouched
    ws.cleanup()
