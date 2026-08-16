"""Structure-aware chunking via the stdlib `ast` (Python-only benchmark → zero deps).

Each function/method/class becomes a chunk with its file path + line span; a module-header
chunk captures imports/constants. Files that don't parse (e.g. Py2 remnants) fall back to
fixed line windows so nothing is silently dropped.
"""

from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Chunk:
    path: str
    start_line: int
    end_line: int
    kind: str  # module | class | function | block
    name: str
    text: str

    @property
    def id(self) -> str:
        return f"{self.path}:{self.start_line}-{self.end_line}"


def _fallback_chunks(path: str, source: str, window: int = 50) -> list[Chunk]:
    lines = source.splitlines()
    out = []
    for i in range(0, len(lines), window):
        seg = lines[i : i + window]
        if any(s.strip() for s in seg):
            out.append(Chunk(path, i + 1, i + len(seg), "block", "<block>", "\n".join(seg)))
    return out


def chunk_python(path: str, source: str) -> list[Chunk]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # old repos have invalid escapes -> SyntaxWarning noise
            tree = ast.parse(source)
    except SyntaxError:
        return _fallback_chunks(path, source)
    lines = source.splitlines()
    chunks: list[Chunk] = []
    first_def: int | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            first_def = start if first_def is None else min(first_def, start)
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            chunks.append(
                Chunk(path, start, end, kind, node.name, "\n".join(lines[start - 1 : end]))
            )
    header_end = (first_def - 1) if first_def else len(lines)
    header = "\n".join(lines[:header_end]).strip()
    if header:
        chunks.append(Chunk(path, 1, max(1, header_end), "module", "<module>", header))
    return chunks or _fallback_chunks(path, source)


def chunk_repo(root, max_file_bytes: int = 200_000) -> list[Chunk]:
    root = Path(root)
    out: list[Chunk] = []
    for p in sorted(root.rglob("*.py")):
        if ".git" in p.parts:
            continue
        try:
            if p.stat().st_size > max_file_bytes:
                continue
            source = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        out.extend(chunk_python(str(p.relative_to(root)), source))
    return out
