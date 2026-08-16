"""Slice A tests: instance mapping, cache-backed loading/sampling, repo clone-cache +
checkout (against a local fixture repo — no network), and env spec generation."""

import json
import subprocess

import pytest

from codeagent.sandbox import swebench
from codeagent.sandbox.envs import EnvError, dockerfile_for, image_tag, spec_for
from codeagent.sandbox.repocache import RepoCache
from codeagent.sandbox.swebench import instance_from_row, load_lite, select_subset

RAW_ROW = {
    "instance_id": "psf__requests-1234",
    "repo": "psf/requests",
    "base_commit": "abc123",
    "problem_statement": "Session headers are dropped.",
    "hints_text": "",
    "test_patch": "diff --git a/test_x.py ...",
    "patch": "diff --git a/requests/sessions.py ...",
    "FAIL_TO_PASS": '["test_x::test_headers"]',
    "PASS_TO_PASS": '["test_x::test_ok", "test_x::test_other"]',
    "environment_setup_commit": "",
    "version": "2.3",
}


def test_instance_from_row_maps_and_parses_lists():
    inst = instance_from_row(RAW_ROW)
    assert inst.instance_id == "psf__requests-1234"
    assert inst.fail_to_pass == ["test_x::test_headers"]
    assert len(inst.pass_to_pass) == 2
    assert inst.environment_setup_commit == "abc123"  # falls back to base_commit


def _write_cache(monkeypatch, tmp_path, rows):
    monkeypatch.setattr(swebench, "CACHE_DIR", tmp_path / "swebench")
    f = tmp_path / "swebench" / "lite_test.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(rows))


def test_load_lite_reads_cache_offline(monkeypatch, tmp_path):
    _write_cache(monkeypatch, tmp_path, [RAW_ROW])
    (inst,) = load_lite()
    assert inst.repo == "psf/requests"


def test_load_lite_missing_cache_says_fetch(monkeypatch, tmp_path):
    monkeypatch.setattr(swebench, "CACHE_DIR", tmp_path / "nope")
    with pytest.raises(FileNotFoundError, match="bench fetch"):
        load_lite()


def test_select_subset_filters_to_supported_repos_and_is_reproducible(monkeypatch, tmp_path):
    rows = [dict(RAW_ROW, instance_id=f"psf__requests-{i}") for i in range(6)]
    rows.append(dict(RAW_ROW, instance_id="sklearn__sklearn-1", repo="scikit-learn/scikit-learn"))
    _write_cache(monkeypatch, tmp_path, rows)
    ids = select_subset(n=4, seed=0)
    assert len(ids) == 4
    assert all(i.startswith("psf__requests") for i in ids)  # unsupported repo excluded
    assert ids == select_subset(n=4, seed=0)  # reproducible
    assert len(select_subset(n=100, repos=[])) == 7  # empty filter = all of Lite


@pytest.fixture
def fixture_repo(tmp_path):
    repo = tmp_path / "upstream"
    repo.mkdir()

    def git(*args):
        subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (repo / "a.py").write_text("VERSION = 1\n")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    sha1 = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    (repo / "a.py").write_text("VERSION = 2\n")
    git("add", "-A")
    git("commit", "-q", "-m", "two")
    return repo, sha1


def test_repocache_checkout_at_sha(fixture_repo, tmp_path):
    upstream, sha1 = fixture_repo
    cache = RepoCache(root=tmp_path / "cache")
    co = cache.checkout("fix/ture", sha1, url=str(upstream))
    assert (co / "a.py").read_text() == "VERSION = 1\n"  # old commit, not tip
    assert cache.checkout("fix/ture", sha1, url=str(upstream)) == co  # idempotent
    assert cache.clone_dir("fix/ture").exists()  # bare clone cached


def test_repocache_relative_root_places_worktree_correctly(fixture_repo, tmp_path, monkeypatch):
    """Regression: with a RELATIVE cache root, the worktree must still land under the root.
    `git -C <clone> worktree add <relative-dest>` resolves dest against the clone dir, so the
    naive relative path lands inside .cache/repos/<clone>.git/ instead. RepoCache resolves the
    root to absolute to prevent this — the case the absolute-tmp_path test above never hit."""
    upstream, sha1 = fixture_repo
    monkeypatch.chdir(tmp_path)
    co = RepoCache(root=".cache").checkout("fix/ture", sha1, url=str(upstream))
    assert co.is_dir()
    assert (co / "a.py").read_text() == "VERSION = 1\n"
    assert "repos" not in co.parts  # not nested inside the bare clone


def test_env_specs():
    df = dockerfile_for("psf/requests")
    assert df.startswith("FROM python:3.9-slim")
    assert "pip install --no-cache-dir -e ." in df and "COPY . /repo" in df
    assert "runtests.py" in spec_for("django/django").test_cmd
    assert image_tag("psf__requests-1234") == "codeagent-inst-psf__requests-1234"
    with pytest.raises(EnvError, match="Supported repo families"):
        spec_for("unknown/repo")
