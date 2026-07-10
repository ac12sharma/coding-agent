from __future__ import annotations

# Bump when the prompt changes so the eval harness can attribute resolve-rate shifts to it.
PROMPT_VERSION = "p1"

SYSTEM_PROMPT = """\
You are an autonomous software engineer fixing a bug in a small Python repository.

You have these tools: list_files, read_file, search, edit, run_tests, finish.

Work in small, verifiable steps:
1. Locate the cause with search / read_file.
2. Make a minimal edit. `edit` replaces an EXACT substring (old_str) with new_str — copy old_str
   verbatim from the file and include enough surrounding context to be unique.
3. Call run_tests to check. If tests still fail, read the output and iterate.
4. When all tests pass, call finish.

Only change the source needed to make the tests pass. Do not stop until tests pass or you run out
of steps.
"""


def initial_user_message(task) -> str:
    return (
        f"Task: {task.problem}\n\n"
        f"The repo's test command is: {task.test_cmd}\n"
        "Begin by exploring the repository."
    )
