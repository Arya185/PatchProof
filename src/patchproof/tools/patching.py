"""Candidate patch construction and validation.

The model proposes *edits* (path, exact old text, new text). The controller builds the unified diff
deterministically from the immutable snapshot, validates it, and applies it only to the isolated
candidate workspace. Models never write a diff by hand, which removes malformed-hunk failures.
"""

from __future__ import annotations

import difflib
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from patchproof.tools.policy import sensitive_part

MAX_PATCH_BYTES = 200_000
MAX_EDITS = 20
PROTECTED_NAMES = frozenset(
    {"conftest.py", "pytest.ini", "setup.cfg", "tox.ini", "setup.py", "pyproject.toml",
     "MANIFEST.in", "requirements.txt", ".gitattributes", ".gitignore", ".gitmodules",
     "freeze_manifest.json", "specs.json", "ecv_runner.py", "verification_results.json"}
)  # fmt: skip
PROTECTED_PARTS = frozenset(
    {
        ".github",
        ".circleci",
        ".travis",
        "patchproof",
        "audit",
        "evaluator_private",
        "ecv",
        "results",
    }
)


@dataclass(frozen=True)
class Edit:
    path: str
    old_text: str
    new_text: str


def is_test_path(rel: str) -> bool:
    p = PurePosixPath(rel)
    return (
        "tests" in p.parts
        or "test" in p.parts
        or p.name.startswith("test_")
        or p.name.endswith("_tests.py")
    )


def check_path(rel: str, root: Path, *, allow_tests: bool = False) -> None:
    """Raise ValueError for any path the candidate patch must not touch."""
    if not rel or "\0" in rel or os.path.isabs(rel) or rel.startswith("~"):
        raise ValueError(f"unsafe patch path: {rel!r}")
    pp = PurePosixPath(rel)
    if ".." in pp.parts or "\\" in rel:
        raise ValueError(f"unsafe patch path: {rel!r}")
    if sensitive_part(rel):
        raise ValueError(f"patch touches sensitive path: {rel!r}")
    if pp.name in PROTECTED_NAMES or PROTECTED_PARTS & set(pp.parts):
        raise ValueError(f"patch touches protected path: {rel!r}")
    if not allow_tests and is_test_path(rel):
        raise ValueError(f"patch would modify tests (test weakening is forbidden): {rel!r}")
    # no symlink along the path inside the candidate root, and the final target is not a link
    cur = root.resolve()
    for part in pp.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"patch path traverses a symlink: {rel!r}")
    resolved = (root / rel).resolve()
    if root.resolve() not in resolved.parents:
        raise ValueError(f"patch path escapes the candidate workspace: {rel!r}")


def validate_patch_text(patch: str, root: Path, *, allow_tests: bool = False) -> list[str]:
    """Static validation of a unified diff. Returns the touched paths."""
    if len(patch.encode()) > MAX_PATCH_BYTES:
        raise ValueError("patch too large")
    if "GIT binary patch" in patch or any(
        line.startswith("Binary files ") for line in patch.splitlines()
    ):
        raise ValueError("binary patches are not allowed")
    paths: list[str] = []
    for line in patch.splitlines():
        if line.startswith(("--- ", "+++ ")):
            raw = line[4:].split("\t")[0].strip()
            if raw == "/dev/null":
                if line.startswith("+++ "):
                    raise ValueError("file deletion is not allowed")
                continue
            raw = raw[2:] if raw.startswith(("a/", "b/")) else raw
            check_path(raw, root, allow_tests=allow_tests)
            paths.append(raw)
        elif line.startswith(("rename ", "copy ", "similarity ")) or "mode 120000" in line:
            raise ValueError("renames, copies and symlink changes are not allowed")
        elif line.startswith(("old mode", "new mode", "deleted file mode")):
            raise ValueError("mode changes and deletions are not allowed")
    if not paths:
        raise ValueError("patch touches no files")
    return sorted(set(paths))


def _excerpt(lines: list[str], center: int, radius: int = 6) -> str:
    lo, hi = max(0, center - radius), min(len(lines), center + radius + 1)
    return "\n".join(f"{i + 1:>5}| {lines[i]}" for i in range(lo, hi))[:1500]


def _hint(content: str, old_text: str, found: int) -> str:
    """Actionable, bounded recovery hint using the (permitted) snapshot source itself."""
    lines = content.splitlines()
    if found > 1:
        first = next((ln for ln in old_text.splitlines() if ln.strip()), old_text)
        hits = [i for i, ln in enumerate(lines) if first.strip() and first.strip() in ln][:5]
        where = ", ".join(str(i + 1) for i in hits)
        return (
            f"; it occurs {found} times (first-line matches near lines {where}). Include more "
            "surrounding lines so old_text is unique"
        )
    first = next((ln.strip() for ln in old_text.splitlines() if ln.strip()), "")
    if not first:
        return ""
    stripped = [ln.strip() for ln in lines]
    close = difflib.get_close_matches(first, stripped, n=1, cutoff=0.6)
    if not close:
        return "; no similar line found (re-read the file; whitespace and indentation must match exactly)"
    idx = stripped.index(close[0])
    return (
        f"; closest existing line {idx + 1}: {lines[idx]!r} (copy text exactly, including "
        f"indentation). Current source around it:\n{_excerpt(lines, idx)}"
    )


def build_diff(snapshot: Path, edits: list[Edit]) -> str:
    """Unified diff (git style) of `edits` applied to the immutable snapshot."""
    if not edits or len(edits) > MAX_EDITS:
        raise ValueError(f"1..{MAX_EDITS} edits required")
    contents: dict[str, str | None] = {}
    for e in edits:
        check_path(e.path, snapshot, allow_tests=False)
        if e.path not in contents:
            f = snapshot / e.path
            contents[e.path] = f.read_text("utf-8") if f.is_file() else None
        cur = contents[e.path]
        if cur is None:
            if e.old_text != "":
                raise ValueError(f"{e.path}: file does not exist; use empty old_text to create it")
            contents[e.path] = e.new_text
            continue
        if e.old_text == "":
            raise ValueError(f"{e.path}: empty old_text only allowed for new files")
        n = cur.count(e.old_text)
        if n != 1:
            raise ValueError(
                f"{e.path}: old_text must match exactly once (found {n}){_hint(cur, e.old_text, n)}"
            )
        contents[e.path] = cur.replace(e.old_text, e.new_text, 1)
    out: list[str] = []
    for path in sorted(contents):
        new = contents[path]
        assert new is not None
        f = snapshot / path
        old = f.read_text("utf-8") if f.is_file() else None
        if old == new:
            continue
        for label, text in (("old", old), ("new", new)):
            if text and not text.endswith("\n"):
                raise ValueError(f"{path}: {label} content lacks a trailing newline (unsupported)")
        a = (old or "").splitlines(keepends=True)
        b = new.splitlines(keepends=True)
        header = [f"diff --git a/{path} b/{path}\n"]
        if old is None:
            header.append("new file mode 100644\n")
        body = list(
            difflib.unified_diff(
                a, b, fromfile="/dev/null" if old is None else f"a/{path}", tofile=f"b/{path}", n=3
            )
        )
        out.append("".join(header + body))
    if not out:
        raise ValueError("edits produce no change")
    return "".join(out)


def patch_sha256(patch: str) -> str:
    return hashlib.sha256(patch.encode()).hexdigest()
