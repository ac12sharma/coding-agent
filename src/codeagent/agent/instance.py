"""Prepare a real SWE-bench instance for the agent: checkout, env image, retriever, Task.
Shared by `solve --instance` and orchestrator workers."""

from __future__ import annotations

from pathlib import Path

from codeagent.agent.task import Task, files_from_test_ids
from codeagent.config import Config


def prepare_instance_task(instance_id: str, cfg: Config | None = None, split: str = "test"):
    """Returns (task, retriever). Builds the env image if missing (network ON for the build)."""
    from codeagent.eval.harness import image_exists
    from codeagent.retrieval.index import RepoIndex
    from codeagent.sandbox.envs import build_instance_image, image_tag, spec_for
    from codeagent.sandbox.repocache import RepoCache
    from codeagent.sandbox.swebench import get_instance

    inst = get_instance(instance_id, split=split)
    checkout = RepoCache().checkout(inst.repo, inst.base_commit)
    tag = image_tag(inst.instance_id)
    if not image_exists(tag):
        build_instance_image(inst, checkout)
    # Feedback channel (oracle-files, labeled): F2P test FILES as they exist at base_commit.
    # The gold test_patch is never shown to the agent; harness scoring is unaffected.
    feedback = files_from_test_ids(inst.fail_to_pass)
    test_cmd = spec_for(inst.repo).test_cmd.format(tests=" ".join(feedback))
    idx_dir = Path(".cache/index") / f"{inst.repo.replace('/', '__')}@{inst.base_commit[:12]}"
    retriever = RepoIndex.build_or_load(checkout, idx_dir, embedder=None)  # BM25 on this box
    task = Task(inst.instance_id, inst.problem_statement, test_cmd,
                repo_dir=checkout, image=tag)
    return task, retriever
