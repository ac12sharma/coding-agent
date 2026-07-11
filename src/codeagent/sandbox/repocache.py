"""Clone-cache for benchmark repos, keyed by repo, with checkouts keyed by repo@sha.

One bare clone per repo (objects only, fetched once), then cheap detached git worktrees per
base_commit. Everything lives under a project-local cache root so disk usage is visible and
easy to reclaim.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

DEFAULT_CACHE_ROOT = Path(".cache")


class RepoCacheError(RuntimeError):
    pass


def _run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, cwd=cwd, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RepoCacheError(f"{' '.join(args)} failed: {proc.stderr.strip()[:500]}")
    return proc


class RepoCache:
    def __init__(self, root: Path | str = DEFAULT_CACHE_ROOT):
        # Resolve to absolute: `git -C <clone> worktree add <dest>` resolves a *relative* dest
        # against the clone dir, not our cwd — absolute paths make placement unambiguous.
        root = Path(root).resolve()
        self.repos_dir = root / "repos"
        self.checkouts_dir = root / "checkouts"

    def _default_url(self, repo: str) -> str:
        return f"https://github.com/{repo}.git"

    def clone_dir(self, repo: str) -> Path:
        return self.repos_dir / (repo.replace("/", "__") + ".git")

    def ensure_clone(self, repo: str, url: str | None = None) -> Path:
        """Bare-clone the repo once; reuse thereafter."""
        dest = self.clone_dir(repo)
        if dest.exists():
            return dest
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--bare", url or self._default_url(repo), str(dest)])
        return dest

    def checkout(self, repo: str, sha: str, url: str | None = None) -> Path:
        """Materialize repo@sha as a detached worktree; idempotent per (repo, sha)."""
        clone = self.ensure_clone(repo, url)
        dest = self.checkouts_dir / f"{repo.replace('/', '__')}@{sha[:12]}"
        if dest.exists():
            return dest
        self.checkouts_dir.mkdir(parents=True, exist_ok=True)
        try:
            _run(["git", "-C", str(clone), "worktree", "add", "--detach", str(dest), sha])
        except RepoCacheError:
            # sha not in the clone (e.g. clone predates it) — fetch it explicitly and retry
            _run(["git", "-C", str(clone), "fetch", "origin", sha])
            _run(["git", "-C", str(clone), "worktree", "add", "--detach", str(dest), sha])
        return dest

    def remove_checkout(self, repo: str, sha: str) -> None:
        dest = self.checkouts_dir / f"{repo.replace('/', '__')}@{sha[:12]}"
        if not dest.exists():
            return
        clone = self.clone_dir(repo)
        try:
            _run(["git", "-C", str(clone), "worktree", "remove", "--force", str(dest)])
        except RepoCacheError:
            import shutil

            shutil.rmtree(dest, ignore_errors=True)
