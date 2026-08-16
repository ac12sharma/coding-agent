"""Per-repo Docker env specs and instance image builds.

Deliberately NOT the official SWE-bench per-instance images (3GB+ each, mostly x86_64 —
unusable on an 8GB arm64 laptop). Instead: a starter spec per pure-Python repo family, a
generated Dockerfile, and one slim image per instance (layers shared across a family via
Docker's build cache). Trade-off documented in the README: results are on a Lite subset with
self-built envs; official-harness parity is future work.

These specs are starters — refined as instances are actually exercised by the eval harness.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class EnvError(RuntimeError):
    pass


@dataclass(frozen=True)
class RepoSpec:
    family: str
    python: str = "3.9"  # broad-compat default for the Lite era of these repos
    apt: tuple[str, ...] = ()
    install: str = "pip install --no-cache-dir -e ."
    extra_pip: str = "pytest"
    # {tests} is filled with instance test ids by the eval harness (slice C)
    test_cmd: str = "python -m pytest -q --no-header {tests}"


SPECS: dict[str, RepoSpec] = {
    "django/django": RepoSpec("django", test_cmd="python tests/runtests.py --parallel=1 {tests}"),
    "pallets/flask": RepoSpec("flask"),
    "psf/requests": RepoSpec("requests"),
    "pytest-dev/pytest": RepoSpec("pytest", extra_pip=""),
    "sympy/sympy": RepoSpec("sympy"),
    "sphinx-doc/sphinx": RepoSpec("sphinx"),
    "pylint-dev/pylint": RepoSpec("pylint"),
}


def supported_repos() -> list[str]:
    return sorted(SPECS)


def spec_for(repo: str) -> RepoSpec:
    if repo not in SPECS:
        raise EnvError(
            f"no env spec for {repo!r}. Supported repo families: {', '.join(supported_repos())}"
        )
    return SPECS[repo]


def image_tag(instance_id: str) -> str:
    return "codeagent-inst-" + re.sub(r"[^a-z0-9_.-]+", "-", instance_id.lower())


def dockerfile_for(repo: str) -> str:
    spec = spec_for(repo)
    apt = " ".join(("git", *spec.apt))
    extra = f" {spec.extra_pip}" if spec.extra_pip else ""
    return (
        f"FROM python:{spec.python}-slim\n"
        f"RUN apt-get update && apt-get install -y --no-install-recommends {apt} "
        "&& rm -rf /var/lib/apt/lists/*\n"
        "WORKDIR /repo\n"
        "COPY . /repo\n"
        f"RUN {spec.install}{extra and f' && pip install --no-cache-dir{extra}'}\n"
    )


DOCKERIGNORE = ".git\n"


def build_instance_image(instance, checkout_dir: Path, log=print) -> str:
    """Build the per-instance image from a checkout at base_commit. Returns the image tag.

    The build (network ON: pip installs the repo) is separate from test runs (network OFF in
    DockerRunner) — that split is what keeps the sandbox honest.
    """
    checkout_dir = Path(checkout_dir)
    (checkout_dir / "Dockerfile.codeagent").write_text(dockerfile_for(instance.repo))
    (checkout_dir / ".dockerignore").write_text(DOCKERIGNORE)
    tag = image_tag(instance.instance_id)
    log(f"[env] building {tag} (python {spec_for(instance.repo).python}, {instance.repo})")
    proc = subprocess.run(
        ["docker", "build", "-f", "Dockerfile.codeagent", "-t", tag, "."],
        cwd=checkout_dir,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if proc.returncode != 0:
        raise EnvError(f"docker build failed for {tag}:\n{proc.stdout[-2000:]}")
    return tag
