"""Extract the set of files a patch touches — the gold answer for localization recall@k."""

from __future__ import annotations

import re

_DIFF_GIT = re.compile(r"^diff --git a/(.+?) b/(.+?)\s*$", re.M)
_PLUS = re.compile(r"^\+\+\+ b/(.+?)\s*$", re.M)


def files_in_patch(patch: str) -> list[str]:
    files: list[str] = []
    for m in _DIFF_GIT.finditer(patch or ""):
        files.append(m.group(2))
    if not files:  # fall back to +++ headers if no `diff --git` lines
        for m in _PLUS.finditer(patch or ""):
            if m.group(1) != "/dev/null":
                files.append(m.group(1))
    seen: set[str] = set()
    out: list[str] = []
    for f in files:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out
