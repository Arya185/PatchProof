"""Deterministic, non-executing repository chunker (Python AST + bounded text chunks).

Source is only ever parsed with `ast.parse` (never imported or executed). Historical syntax the
host parser rejects falls back to labelled line windows (parser="line_fallback").
"""

from __future__ import annotations

import ast
import hashlib
import json
import warnings
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from patchproof.errors import PolicyViolation
from patchproof.tools.policy import resolve_in_workspace, sensitive_part

SKIP_DIRS = frozenset(
    {".git", ".hg", ".svn", "__pycache__", ".tox", ".nox", "node_modules", "build", "dist",
     ".venv", "venv", "env", ".eggs", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".cache"}
)  # fmt: skip
TEXT_DOC_SUFFIXES = (".rst", ".md", ".txt")
MAX_FILE_BYTES = 1_000_000
MAX_CHUNK_LINES = 80
WINDOW_LINES = 60
WINDOW_OVERLAP = 10
DOC_CHUNK_LINES = 40
MIN_CHUNK_LINES = 1


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    case_id: str
    base_commit: str
    path: str
    start_line: int
    end_line: int
    symbol: str
    chunk_type: str  # function | method | class | class_header | module | test | doc | line_window
    content: str
    content_sha256: str
    parent_symbol: str | None
    parser: str  # ast | line_fallback | text
    est_tokens: int
    also_at: tuple[tuple[str, int, int], ...] = field(default=())  # deduplicated provenance

    def to_json(self) -> str:
        d = asdict(self)
        d["also_at"] = [list(x) for x in self.also_at]
        return json.dumps(d, sort_keys=True)

    @classmethod
    def from_json(cls, line: str) -> Chunk:
        d = json.loads(line)
        d["also_at"] = tuple(tuple(x) for x in d.get("also_at", []))
        return cls(**d)


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_chunk_id(
    case_id: str, commit: str, path: str, start: int, end: int, symbol: str, kind: str
) -> str:
    key = f"{case_id}\0{commit}\0{path}\0{start}\0{end}\0{symbol}\0{kind}"
    return "ch_" + hashlib.sha256(key.encode()).hexdigest()[:16]


def _is_test_path(rel: str) -> bool:
    p = Path(rel)
    return "tests" in p.parts or p.name.startswith("test_") or p.name.endswith("_tests.py")


class _Builder:
    def __init__(self, case_id: str, commit: str, rel: str, lines: list[str], parser: str) -> None:
        self.case_id, self.commit, self.rel, self.lines, self.parser = (
            case_id,
            commit,
            rel,
            lines,
            parser,
        )
        self.is_test_file = _is_test_path(rel)
        self.out: list[Chunk] = []

    def add(self, start: int, end: int, symbol: str, kind: str, parent: str | None) -> None:
        """1-based inclusive line range; splits oversized ranges, keeping parent info."""
        if end < start:
            return
        if end - start + 1 <= MAX_CHUNK_LINES:
            self._emit(start, end, symbol, kind, parent)
            return
        s = start
        part = 0
        while s <= end:
            e = min(end, s + WINDOW_LINES - 1)
            part += 1
            self._emit(
                s,
                e,
                f"{symbol}#part{part}",
                kind if kind != "function" else "function",
                parent or symbol,
            )
            if e == end:
                break
            s = e - WINDOW_OVERLAP + 1

    def _emit(self, start: int, end: int, symbol: str, kind: str, parent: str | None) -> None:
        text = "".join(self.lines[start - 1 : end])
        if not text.strip():
            return
        self.out.append(
            Chunk(
                chunk_id=make_chunk_id(
                    self.case_id, self.commit, self.rel, start, end, symbol, kind
                ),
                case_id=self.case_id,
                base_commit=self.commit,
                path=self.rel,
                start_line=start,
                end_line=end,
                symbol=symbol,
                chunk_type=kind,
                content=text,
                content_sha256=_sha(text),
                parent_symbol=parent,
                parser=self.parser,
                est_tokens=estimate_tokens(text),
            )
        )


def _node_start(node: ast.AST) -> int:
    decos = getattr(node, "decorator_list", [])
    return min([node.lineno, *[d.lineno for d in decos]])  # type: ignore[attr-defined]


def _walk_scope(
    b: _Builder, body: list[ast.stmt], prefix: str, parent: str | None, in_class: bool
) -> list[tuple[int, int]]:
    """Emit chunks for defs in `body`; return covered line ranges."""
    covered: list[tuple[int, int]] = []
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            name = f"{prefix}{node.name}"
            kind = "method" if in_class else "function"
            if node.name.startswith("test") or (b.is_test_file and not in_class):
                kind = "test" if node.name.startswith("test") else kind
            s, e = _node_start(node), node.end_lineno or node.lineno
            b.add(s, e, name, kind, parent)
            covered.append((s, e))
        elif isinstance(node, ast.ClassDef):
            name = f"{prefix}{node.name}"
            s, e = _node_start(node), node.end_lineno or node.lineno
            first_def = next(
                (
                    c
                    for c in node.body
                    if isinstance(c, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
                ),
                None,
            )
            header_end = (_node_start(first_def) - 1) if first_def else e
            b.add(s, max(s, header_end), name, "class_header" if first_def else "class", parent)
            _walk_scope(b, node.body, name + ".", name, True)
            covered.append((s, e))
    return covered


def chunk_python_source(case_id: str, commit: str, rel: str, source: str) -> list[Chunk]:
    lines = source.splitlines(keepends=True)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source, filename=rel)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        b = _Builder(case_id, commit, rel, lines, "line_fallback")
        _line_windows(b, 1, len(lines), "module")
        return b.out
    b = _Builder(case_id, commit, rel, lines, "ast")
    covered = _walk_scope(b, tree.body, "", None, False)
    # module-level remainder (imports, constants, module docstring) as bounded windows
    taken = set()
    for s, e in covered:
        taken.update(range(s, e + 1))
    run_start: int | None = None
    for ln in range(1, len(lines) + 2):
        free = ln <= len(lines) and ln not in taken
        if free and run_start is None:
            run_start = ln
        elif not free and run_start is not None:
            _module_run(b, run_start, ln - 1)
            run_start = None
    b.out.sort(key=lambda c: (c.start_line, c.end_line, c.symbol))
    return b.out


def _module_run(b: _Builder, start: int, end: int) -> None:
    seg = b.lines[start - 1 : end]
    if sum(1 for line in seg if line.strip()) < 2:
        return
    _line_windows(b, start, end, "module")


def _line_windows(b: _Builder, start: int, end: int, symbol: str) -> None:
    if end < start:
        return
    kind = "line_window" if b.parser == "line_fallback" else "module"
    s, part = start, 0
    while s <= end:
        e = min(end, s + WINDOW_LINES - 1)
        part += 1
        b._emit(s, e, f"<{symbol}>#part{part}", kind, None)
        if e == end:
            break
        s = e - WINDOW_OVERLAP + 1


def chunk_text_source(case_id: str, commit: str, rel: str, source: str) -> list[Chunk]:
    lines = source.splitlines(keepends=True)
    b = _Builder(case_id, commit, rel, lines, "text")
    s, part = 1, 0
    while s <= len(lines):
        e = min(len(lines), s + DOC_CHUNK_LINES - 1)
        part += 1
        b._emit(s, e, f"<doc>#part{part}", "doc", None)
        s = e + 1
    return b.out


def iter_eligible_files(root: Path, evaluator_dir: Path | None = None) -> Iterator[Path]:
    """Sorted, deterministic walk that never follows symlinks and skips ineligible paths."""
    root = root.resolve()
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        subdirs = []
        for p in entries:
            if p.is_symlink():
                continue
            if p.is_dir():
                if (
                    p.name in SKIP_DIRS
                    or p.name.endswith(".egg-info")
                    or p.name == "evaluator_private"
                ):
                    continue
                subdirs.append(p)
            elif p.is_file():
                rel = p.relative_to(root)
                if sensitive_part(rel):
                    continue
                if p.suffix == ".py" or p.suffix in TEXT_DOC_SUFFIXES:
                    yield p
        stack.extend(reversed(subdirs))


def chunk_repository(
    root: Path, *, case_id: str, base_commit: str, evaluator_dir: Path | None = None
) -> tuple[list[Chunk], dict[str, int]]:
    """Chunk an immutable snapshot. Returns (deduplicated chunks, stats)."""
    root = root.resolve()
    stats = {
        "files_seen": 0,
        "files_skipped": 0,
        "ast_files": 0,
        "fallback_files": 0,
        "duplicates_folded": 0,
    }
    raw: list[Chunk] = []
    for path in sorted(
        iter_eligible_files(root, evaluator_dir), key=lambda p: p.relative_to(root).as_posix()
    ):
        rel = path.relative_to(root).as_posix()
        stats["files_seen"] += 1
        try:
            resolve_in_workspace(root, rel, evaluator_dir=evaluator_dir)
            if path.stat().st_size > MAX_FILE_BYTES:
                raise PolicyViolation("FILE_TOO_LARGE", rel)
            data = path.read_bytes()
            if b"\0" in data:
                raise PolicyViolation("BINARY_FILE", rel)
            text = data.decode("utf-8")
        except (PolicyViolation, UnicodeDecodeError, OSError):
            stats["files_skipped"] += 1
            continue
        if path.suffix == ".py":
            chunks = chunk_python_source(case_id, base_commit, rel, text)
            stats[
                "fallback_files" if chunks and chunks[0].parser == "line_fallback" else "ast_files"
            ] += 1
        else:
            chunks = chunk_text_source(case_id, base_commit, rel, text)
        raw.extend(chunks)
    return dedupe(raw, stats), stats


def dedupe(chunks: list[Chunk], stats: dict[str, int] | None = None) -> list[Chunk]:
    """Fold identical-content chunks into the first occurrence, keeping every location."""
    first: dict[str, int] = {}
    extra: dict[str, list[tuple[str, int, int]]] = {}
    out: list[Chunk] = []
    for c in chunks:
        if c.content_sha256 in first and c.chunk_type == out[first[c.content_sha256]].chunk_type:
            extra.setdefault(c.content_sha256, []).append((c.path, c.start_line, c.end_line))
            if stats is not None:
                stats["duplicates_folded"] += 1
        else:
            first.setdefault(c.content_sha256, len(out))
            out.append(c)
    return [
        Chunk(**{**asdict(c), "also_at": tuple(extra.get(c.content_sha256, ()))})
        if c.content_sha256 in extra
        else c
        for c in out
    ]
