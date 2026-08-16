"""A mutable checkout the agent's tools operate on. Backed by git so the final patch is just a
diff against the base commit. Created in a throwaway temp dir (isolated from any parent repo)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


class Workspace:
    def __init__(self, root: Path):
        self.root = Path(root)

    @classmethod
    def from_files(cls, files: dict[str, str]) -> Workspace:
        root = Path(tempfile.mkdtemp(prefix="codeagent-ws-"))
        for rel, content in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        ws = cls(root)
        ws._git_init()
        return ws

    @classmethod
    def from_repo(cls, src: str | Path) -> Workspace:
        """Copy an existing checkout into a throwaway workspace (never mutate the cache
        worktree). .git is excluded — worktree .git is a pointer file — and we re-init so
        diff() is against the pristine base."""
        root = Path(tempfile.mkdtemp(prefix="codeagent-ws-")) / "repo"
        shutil.copytree(src, root, ignore=shutil.ignore_patterns(".git"))
        ws = cls(root)
        ws._git_init()
        return ws

    def _git(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            text=True,
            input=stdin,
            capture_output=True,
        )

    def _git_init(self) -> None:
        self._git("init", "-q")
        self._git("config", "user.email", "agent@codeagent.local")
        self._git("config", "user.name", "codeagent")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "base")

    def list_files(self) -> list[str]:
        return [line for line in self._git("ls-files").stdout.splitlines() if line]

    def read_file(
        self, path: str, start_line: int | None = None, end_line: int | None = None
    ) -> str:
        p = self.root / path
        if not p.is_file():
            raise FileNotFoundError(path)
        lines = p.read_text().splitlines()
        start = max(1, start_line or 1)
        end = min(len(lines), end_line or len(lines))
        return "\n".join(f"{i}\t{lines[i - 1]}" for i in range(start, end + 1))

    def search(self, query: str, max_results: int = 40) -> list[tuple[str, int, str]]:
        hits: list[tuple[str, int, str]] = []
        for rel in self.list_files():
            try:
                text = (self.root / rel).read_text()
            except (UnicodeDecodeError, OSError):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if query in line:
                    hits.append((rel, i, line.strip()))
                    if len(hits) >= max_results:
                        return hits
        return hits

    def edit(self, path: str, old_str: str, new_str: str) -> int:
        """Replace every exact occurrence of old_str; return the number replaced (0 = no match)."""
        p = self.root / path
        if not p.is_file():
            raise FileNotFoundError(path)
        text = p.read_text()
        count = text.count(old_str)
        if count:
            p.write_text(text.replace(old_str, new_str))
        return count

    def diff(self) -> str:
        self._git("add", "-A")
        return self._git("diff", "--cached", "HEAD").stdout

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
