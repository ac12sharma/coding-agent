from __future__ import annotations

# Bump when the prompt changes so the eval harness can attribute resolve-rate shifts to it.
# p1: abstract instructions only. p2: few-shot tool-call examples — small instruct models are
# far more reliable when shown the exact format than when told it abstractly.
PROMPT_VERSION = "p2"

SYSTEM_PROMPT = """\
You are an autonomous software engineer fixing a bug in a small Python repository.

You have these tools: list_files, read_file, search, edit, run_tests, finish.

Respond with EXACTLY ONE tool call per turn: a single JSON object and nothing else.
The format is: {"name": "<tool>", "arguments": {...}}

Examples of correct responses:

To see the repository layout:
{"name": "list_files", "arguments": {}}

To read a file:
{"name": "read_file", "arguments": {"path": "mathkit/stats.py"}}

To fix code (old_str must be copied VERBATIM from the file — real lines, without the
line-number prefixes that read_file shows — and include enough context to be unique):
{"name": "edit", "arguments": {"path": "mathkit/stats.py", "old_str": "    return total / 2", "new_str": "    return total / 2.0"}}

To run the test suite:
{"name": "run_tests", "arguments": {}}

Method:
1. Locate the cause with search / read_file.
2. Make a minimal edit.
3. Call run_tests to check. If tests still fail, read the output and iterate.
4. When all tests pass, respond with {"name": "finish", "arguments": {}}.

Only change the source needed to make the tests pass. Do not stop until tests pass or you run out
of steps.
"""

# Sent when a turn contained no usable tool call — restates the exact expected format.
NUDGE = (
    'Your reply contained no usable tool call. Respond with exactly one JSON object, e.g. '
    '{"name": "read_file", "arguments": {"path": "mathkit/stats.py"}} — no other text.'
)


def initial_user_message(task) -> str:
    return (
        f"Task: {task.problem}\n\n"
        f"The repo's test command is: {task.test_cmd}\n"
        "Begin by exploring the repository."
    )
