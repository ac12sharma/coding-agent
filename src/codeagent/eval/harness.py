"""Resolve-rate evaluation: apply the candidate patch + the gold test_patch, run
FAIL_TO_PASS ∪ PASS_TO_PASS in the sandbox, and mark the instance resolved iff all of them pass.

`evaluate_patch` is runner-agnostic (LocalRunner for tests, DockerRunner for real instances).
"""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass


@dataclass
class InstanceResult:
    instance_id: str
    resolved: bool
    exit_code: int
    passed: int = 0
    failed: int = 0
    errors: int = 0
    duration_s: float = 0.0
    error: str | None = None  # infra failure (patch didn't apply, build/docker error)


def image_exists(tag: str) -> bool:
    return (
        subprocess.run(
            ["docker", "image", "inspect", tag],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def evaluate_patch(
    *,
    instance_id,
    repo_dir,
    patch,
    test_patch,
    test_cmd_template,
    fail_to_pass,
    pass_to_pass,
    runner,
    image=None,
    timeout=None,
) -> InstanceResult:
    test_ids = list(fail_to_pass) + list(pass_to_pass)
    tests = " ".join(shlex.quote(t) for t in test_ids)
    test_cmd = test_cmd_template.format(tests=tests)
    # candidate patch (source) + gold test_patch (the tests that check the fix)
    full_patch = "\n".join(p for p in (patch, test_patch) if p and p.strip()) or None
    start = time.monotonic()
    try:
        exec_res, summary = runner.run_tests(
            repo_dir=repo_dir, test_cmd=test_cmd, patch=full_patch, image=image, timeout=timeout
        )
    except Exception as e:  # patch failed to apply, build/docker error, etc. — not a crash
        return InstanceResult(
            instance_id,
            False,
            -1,
            error=f"{type(e).__name__}: {e}"[:300],
            duration_s=time.monotonic() - start,
        )
    resolved = exec_res.exit_code == 0 and not exec_res.timed_out
    return InstanceResult(
        instance_id,
        resolved,
        exec_res.exit_code,
        summary.passed,
        summary.failed,
        summary.errors,
        round(exec_res.duration_s, 1),
    )


def evaluate_instance(
    instance, patch, *, runner, cache, config, log=lambda *_: None, build=True
) -> InstanceResult:
    from codeagent.sandbox.envs import build_instance_image, image_tag, spec_for
    from codeagent.sandbox.runner import DockerRunner

    checkout = cache.checkout(instance.repo, instance.base_commit)
    image = None
    if isinstance(runner, DockerRunner):
        image = image_tag(instance.instance_id)
        if build and not image_exists(image):
            build_instance_image(instance, checkout, log=log)
    spec = spec_for(instance.repo)
    return evaluate_patch(
        instance_id=instance.instance_id,
        repo_dir=checkout,
        patch=patch,
        test_patch=instance.test_patch,
        test_cmd_template=spec.test_cmd,
        fail_to_pass=instance.fail_to_pass,
        pass_to_pass=instance.pass_to_pass,
        runner=runner,
        image=image,
        timeout=config.sandbox_timeout_sec,
    )
