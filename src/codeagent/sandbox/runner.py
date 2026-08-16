"""Test-execution sandbox.

Two backends behind one interface, mirroring the orchestrator's Local/Distributed split:

* ``DockerRunner`` — the real thing: an isolated container with no network, capped cpu/mem,
  and a wall-clock timeout. Used from Phase 1 on. Requires Docker.
* ``LocalRunner``  — runs on the host with NO isolation. For Docker-free smoke tests / CI.

Both stage the repo into a throwaway directory and apply the candidate patch host-side, so
the container image only needs a test runner (no git), and the caller's repo stays pristine.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Protocol

from codeagent.config import Config
from codeagent.sandbox.models import ExecResult, TestSummary
from codeagent.sandbox.parse import parse_pytest


class PatchError(RuntimeError):
    pass


def _apply_patch(repo_dir: Path, patch: str) -> None:
    proc = subprocess.run(
        ["git", "apply", "-p1", "-"],
        input=patch,
        text=True,
        cwd=repo_dir,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise PatchError(proc.stderr.strip() or "git apply failed")


def _stage_repo(repo_dir: Path, patch: str | None) -> Path:
    """Copy the repo into a throwaway dir and apply the patch there (host-side).

    .git is excluded: for cache worktrees it's a pointer file that breaks git inside the
    copy, and the sandbox never needs history — `git apply` works fine without a repo.
    """
    tmp = Path(tempfile.mkdtemp(prefix="codeagent-stage-"))
    work = tmp / "repo"
    shutil.copytree(repo_dir, work, ignore=shutil.ignore_patterns(".git"))
    if patch:
        _apply_patch(work, patch)
    return work


class Runner(Protocol):
    def run_tests(
        self,
        *,
        repo_dir: str | Path,
        test_cmd: str,
        workdir: str | None = None,
        patch: str | None = None,
        timeout: int | None = None,
        image: str | None = None,
    ) -> tuple[ExecResult, TestSummary]: ...


class LocalRunner:
    """Runs tests on the host with no isolation. Smoke tests / Docker-free CI only."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config.load(dotenv=None)

    def run_tests(self, *, repo_dir, test_cmd, workdir=None, patch=None, timeout=None, image=None):
        # `image` is meaningless without Docker — accepted and ignored for interface parity
        timeout = timeout or self.config.sandbox_timeout_sec
        work = _stage_repo(Path(repo_dir), patch)
        # Make the active interpreter's bin dir (e.g. the venv) win on PATH, so `python` /
        # `pytest` in the test command resolve to the environment that actually has the deps.
        bindir = str(Path(sys.executable).parent)
        env = {**os.environ, "PATH": bindir + os.pathsep + os.environ.get("PATH", "")}
        try:
            start = time.monotonic()
            timed_out = False
            try:
                proc = subprocess.run(
                    test_cmd,
                    shell=True,
                    cwd=work,
                    text=True,
                    env=env,
                    capture_output=True,
                    timeout=timeout,
                )
                code, out, err = proc.returncode, proc.stdout, proc.stderr
            except subprocess.TimeoutExpired as e:
                timed_out = True
                code = 124
                out = e.stdout or ""
                err = (e.stderr or "") + "\n[timed out]"
            dur = time.monotonic() - start
            return ExecResult(code, out, err, dur, timed_out), parse_pytest(out + "\n" + err, code)
        finally:
            shutil.rmtree(work.parent, ignore_errors=True)


class DockerRunner:
    """Runs tests inside an isolated container. The real sandbox from Phase 1 on."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config.load(dotenv=None)

    def _docker(self, *args, stdin: str | None = None, timeout: int | None = None):
        return subprocess.run(
            ["docker", *args],
            input=stdin,
            text=True,
            capture_output=True,
            timeout=timeout,
        )

    def run_tests(self, *, repo_dir, test_cmd, workdir=None, patch=None, timeout=None, image=None):
        cfg = self.config
        workdir = workdir or cfg.sandbox_workdir
        timeout = timeout or cfg.sandbox_timeout_sec
        work = _stage_repo(Path(repo_dir), patch)
        name = f"codeagent-{uuid.uuid4().hex[:12]}"
        try:
            create = self._docker(
                "create",
                "--name",
                name,
                "--network",
                cfg.sandbox_network,
                "--memory",
                cfg.sandbox_memory,
                "--cpus",
                str(cfg.sandbox_cpus),
                "--pids-limit",
                "512",
                "--workdir",
                workdir,
                image or cfg.sandbox_image,
                "sleep",
                "infinity",
            )
            if create.returncode != 0:
                raise RuntimeError(f"docker create failed: {create.stderr.strip()}")
            self._docker("start", name)
            self._docker("cp", f"{work}/.", f"{name}:{workdir}")
            start = time.monotonic()
            timed_out = False
            try:
                run = self._docker(
                    "exec",
                    name,
                    "sh",
                    "-lc",
                    f"timeout {int(timeout)} {test_cmd}",
                    timeout=timeout + 30,
                )
                code, out, err = run.returncode, run.stdout, run.stderr
                timed_out = code == 124
            except subprocess.TimeoutExpired:
                timed_out = True
                code, out, err = 124, "", "[docker exec timed out]"
            dur = time.monotonic() - start
            return ExecResult(code, out, err, dur, timed_out), parse_pytest(out + "\n" + err, code)
        finally:
            self._docker("rm", "-f", name)
            shutil.rmtree(work.parent, ignore_errors=True)


def get_runner(name: str, config: Config | None = None) -> Runner:
    name = (name or "docker").lower()
    if name == "local":
        return LocalRunner(config)
    if name == "docker":
        return DockerRunner(config)
    raise ValueError(f"unknown runner {name!r} (expected 'docker' or 'local')")
