"""Tool schemas (advertised to the model) and their execution against a Workspace + sandbox."""

from __future__ import annotations

from dataclasses import dataclass

from codeagent.sandbox.models import TestSummary


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOLS = [
    _fn("list_files", "List all files in the repository.", {}, []),
    _fn(
        "read_file",
        "Read a file (optionally a line range). Returns line-numbered text.",
        {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        },
        ["path"],
    ),
    _fn(
        "search",
        "Search the repo for a substring. Returns path:line: text matches.",
        {"query": {"type": "string"}},
        ["query"],
    ),
    _fn(
        "edit",
        "Replace an EXACT substring in a file. old_str must match the file verbatim.",
        {"path": {"type": "string"}, "old_str": {"type": "string"}, "new_str": {"type": "string"}},
        ["path", "old_str", "new_str"],
    ),
    _fn("run_tests", "Run the repository's test suite and return the result.", {}, []),
    _fn("finish", "Call once the bug is fixed and tests pass.", {"notes": {"type": "string"}}, []),
]


@dataclass
class ToolResult:
    content: str
    finished: bool = False
    test_summary: TestSummary | None = None


class ToolExecutor:
    def __init__(self, workspace, runner, task, max_obs_chars: int = 4000, retriever=None):
        self.workspace = workspace
        self.runner = runner
        self.task = task
        self.max_obs_chars = max_obs_chars
        self.retriever = retriever  # a RepoIndex (or anything with .search); upgrades `search`

    def execute(self, call) -> ToolResult:
        res = self._execute(call)
        if len(res.content) > self.max_obs_chars:
            res.content = res.content[: self.max_obs_chars] + "\n...[truncated]"
        return res

    def _execute(self, call) -> ToolResult:
        name = call.name
        args = call.arguments or {}
        try:
            if name == "list_files":
                return ToolResult("Repo files:\n" + "\n".join(self.workspace.list_files()))
            if name == "read_file":
                return ToolResult(
                    self.workspace.read_file(
                        args["path"], args.get("start_line"), args.get("end_line")
                    )
                )
            if name == "search":
                if self.retriever is not None:
                    chunks = self.retriever.search(args["query"], k=5, method="hybrid")
                    if not chunks:
                        return ToolResult("No matches.")
                    return ToolResult(
                        "\n\n".join(
                            f"{c.path}:{c.start_line}-{c.end_line} ({c.kind} {c.name})\n{c.text[:400]}"
                            for c in chunks
                        )
                    )
                hits = self.workspace.search(args["query"])
                body = "\n".join(f"{p}:{ln}: {txt}" for p, ln, txt in hits) or "No matches."
                return ToolResult(body)
            if name == "edit":
                n = self.workspace.edit(args["path"], args["old_str"], args["new_str"])
                if n == 0:
                    return ToolResult(
                        f"No exact match for old_str in {args['path']} — nothing changed. "
                        "Re-read the file and copy the text verbatim."
                    )
                return ToolResult(f"Edited {args['path']} ({n} replacement(s)).")
            if name == "run_tests":
                _, summary = self.runner.run_tests(
                    repo_dir=self.workspace.root, test_cmd=self.task.test_cmd, image=self.task.image
                )
                head = "PASS" if summary.ok else "FAIL"
                body = "" if summary.ok else "\n" + summary.raw[-1500:]
                return ToolResult(f"[{head}] {summary.summary_line()}{body}", test_summary=summary)
            if name == "finish":
                return ToolResult("Finishing.", finished=True)
            return ToolResult(f"Unknown tool: {name!r}")
        except KeyError as e:
            return ToolResult(f"Missing required argument {e} for tool {name!r}.")
        except FileNotFoundError as e:
            return ToolResult(f"File not found: {e}")
