"""Generic symbol-aware localisation over the immutable historical AST index.

Nothing here knows about any particular repository or bug: symbols are extracted from the *public
issue text*, then looked up in the chunk index built from the snapshot. Provenance (path, lines,
commit, content hash) is preserved for every hit.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from patchproof.retrieval.chunker import Chunk, estimate_tokens, make_chunk_id
from patchproof.retrieval.lexical import BM25Index

LOCALIZATION_VERSION = "2.1"
MAX_SYMBOLS = 10
MAX_DEFS_PER_SYMBOL = 3
MAX_HIERARCHY_CLASSES = 8
MAX_HIERARCHY_DEPTH = 3
MAX_TESTS = 4
MAX_CALLERS = 4
MAX_DOCS = 2
MAX_OUTLINE_CHARS = 1800
GENERIC_NAME_LIMIT = 25  # a name defined in more places than this is too generic to localise

PRIOR = {"definition": 1.0, "base_class": 0.8, "test": 0.6, "caller": 0.4, "doc": 0.4, "file": 0.5}

_BACKTICK = re.compile(r"`([^`\n]{1,120})`")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DOTTED = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+\b")
_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_CAMEL = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+\b|\b[A-Z][a-z]{3,}\b")
_FILE = re.compile(r"\b([\w/.-]+\.(?:py|rst|md))\b")
_EXC = re.compile(r"\b[A-Za-z]+(?:Error|Exception|Warning)\b")
_BASES = re.compile(r"^\s*class\s+\w+\s*\(")
NOISE = frozenset(
    "the this that when then with from into have has had been were was will would should could "
    "what which while where there their these those about after before between because however "
    "python version since return returns import none true false self class def error note also "
    "instances instance object objects value values example examples issue bug".split()
)  # fmt: skip


@dataclass(frozen=True)
class IssueSymbol:
    name: str
    kind: str  # code | camel | call | dotted | file | exception | dunder
    order: int


@dataclass
class SymbolHit:
    chunk: Chunk
    kind: str  # definition | base_class | test | caller | doc | file
    via: str  # the issue symbol (or child class) that led here
    prior: float
    depth: int = 0


@dataclass
class SymbolExpansion:
    symbols: list[IssueSymbol] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)
    hits: list[SymbolHit] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for h in self.hits:
            out[h.kind] = out.get(h.kind, 0) + 1
        return out


def extract_issue_symbols(text: str) -> list[IssueSymbol]:
    """Candidate symbol names mentioned in free text, in order of first appearance."""
    found: dict[str, IssueSymbol] = {}

    def add(name: str, kind: str, pos: int) -> None:
        name = name.strip(".")
        if not name or len(name) < 3 or name.lower() in NOISE:
            return
        if name not in found:
            found[name] = IssueSymbol(name, kind, pos)

    for m in _BACKTICK.finditer(text):
        for i in _IDENT.finditer(m.group(1)):
            add(
                i.group(0),
                "dunder" if i.group(0).startswith("__") else "code",
                m.start() + i.start(),
            )
    for m in _DOTTED.finditer(text):
        for part in m.group(0).split("."):
            add(part, "dunder" if part.startswith("__") else "dotted", m.start())
    for m in re.finditer(r"\b__[A-Za-z0-9_]+__\b", text):
        add(m.group(0), "dunder", m.start())
    for m in _CALL.finditer(text):
        add(m.group(1), "call", m.start())
    for m in _CAMEL.finditer(text):
        add(m.group(0), "camel", m.start())
    for m in _EXC.finditer(text):
        add(m.group(0), "exception", m.start())
    for m in _FILE.finditer(text):
        add(m.group(1), "file", m.start())
    for m in re.finditer(r"\b[a-z]+(?:_[a-z0-9]+)+\b", text):  # snake_case words
        add(m.group(0), "code", m.start())
    return sorted(found.values(), key=lambda s: (s.order, s.name))[: MAX_SYMBOLS * 3]


def _leaf(symbol: str) -> str:
    return symbol.split("#part")[0].split(".")[-1]


def base_class_names(header: str) -> list[str]:
    """Names in `class X(A, B, metaclass=M)`; empty when the class has no explicit bases."""
    m = _BASES.match(header)
    if not m:
        return []
    depth, buf, start = 1, [], m.end()
    for ch in header[start:]:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                break
        buf.append(ch)
    names = []
    for part in "".join(buf).split(","):
        part = part.strip()
        if not part or "=" in part:  # keyword args such as metaclass=
            continue
        names.append(part.split(".")[-1].split("[")[0].strip())
    return [n for n in names if n and n != "object"]


def class_outline(root: Path, chunk: Chunk) -> Chunk | None:
    """Compact, generic outline of a class: bases, docstring first line, class-level assignments
    (e.g. `__slots__`, attributes) and method names. Built from the snapshot file via `ast` only."""
    try:
        src = (root / chunk.path).read_text("utf-8")
        tree = ast.parse(src)
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None
    lines = src.splitlines()
    node = next(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.ClassDef)
            and n.name == _leaf(chunk.symbol)
            and min([n.lineno, *[d.lineno for d in n.decorator_list]]) == chunk.start_line
        ),
        None,
    )
    if node is None:
        return None
    out = [lines[node.lineno - 1].rstrip()]
    doc = ast.get_docstring(node)
    if doc:
        out.append('    """' + doc.strip().splitlines()[0][:160] + ' ..."""')
    methods = []
    for child in node.body:
        if isinstance(child, ast.Assign | ast.AnnAssign | ast.AugAssign):
            seg = lines[child.lineno - 1 : (child.end_lineno or child.lineno)]
            out.extend(s.rstrip()[:200] for s in seg[:4])
        elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            methods.append(child.name)
        elif isinstance(child, ast.ClassDef):
            methods.append(f"class {child.name}")
    out.append(
        "    # methods: "
        + (", ".join(methods[:40]) or "(none)")
        + (" ..." if len(methods) > 40 else "")
    )
    text = "\n".join(out)[:MAX_OUTLINE_CHARS] + "\n"
    end = node.end_lineno or node.lineno
    return Chunk(
        chunk_id=make_chunk_id(
            chunk.case_id,
            chunk.base_commit,
            chunk.path,
            chunk.start_line,
            end,
            chunk.symbol,
            "class_outline",
        ),
        case_id=chunk.case_id,
        base_commit=chunk.base_commit,
        path=chunk.path,
        start_line=chunk.start_line,
        end_line=end,
        symbol=_leaf(chunk.symbol),
        chunk_type="class_outline",
        content=text,
        content_sha256=hashlib.sha256(text.encode()).hexdigest(),
        parent_symbol=chunk.parent_symbol,
        parser="ast",
        est_tokens=estimate_tokens(text),
    )


class SymbolIndex:
    def __init__(self, chunks: list[Chunk], bm25: BM25Index, root: Path) -> None:
        self.chunks, self.bm25, self.root = chunks, bm25, root
        self.defs: dict[str, list[Chunk]] = {}
        for c in chunks:
            if (
                c.chunk_type in ("class", "class_header", "function", "method")
                and "#part" not in c.symbol
            ):
                self.defs.setdefault(_leaf(c.symbol), []).append(c)
        for lst in self.defs.values():
            lst.sort(key=lambda c: (_is_test(c), c.path, c.start_line))
        self._by_id = {c.chunk_id: i for i, c in enumerate(chunks)}

    # ---------------------------------------------------------------- lookup
    def definitions(self, name: str) -> list[Chunk]:
        d = self.defs.get(name, [])
        if len(d) > GENERIC_NAME_LIMIT and len(name) < 6:
            return []
        non_test = [c for c in d if not _is_test(c)]
        pool = non_test or d
        classes = [c for c in pool if c.chunk_type in ("class", "class_header")]
        if (
            classes and name[:1].isupper()
        ):  # a CamelCase name denotes the class, not same-named methods
            pool = classes
        return pool[:MAX_DEFS_PER_SYMBOL]

    def _materialise(self, c: Chunk) -> Chunk:
        if c.chunk_type in ("class", "class_header"):
            return class_outline(self.root, c) or c
        return c

    def hierarchy(self, cls: Chunk, via: str) -> list[SymbolHit]:
        """Breadth-first base-class expansion, bounded in depth and number of classes."""
        hits: list[SymbolHit] = []
        seen = {cls.chunk_id}
        frontier = [(cls, 0)]
        while frontier and len(hits) < MAX_HIERARCHY_CLASSES:
            cur, depth = frontier.pop(0)
            if depth >= MAX_HIERARCHY_DEPTH:
                continue
            for base in base_class_names(cur.content):
                for bd in self.definitions(base):
                    if bd.chunk_type not in ("class", "class_header") or bd.chunk_id in seen:
                        continue
                    seen.add(bd.chunk_id)
                    out = self._materialise(bd)
                    hits.append(
                        SymbolHit(
                            out,
                            "base_class",
                            f"{_leaf(cur.symbol)}",
                            PRIOR["base_class"] - 0.1 * depth,
                            depth + 1,
                        )
                    )
                    frontier.append((bd, depth + 1))
                    if len(hits) >= MAX_HIERARCHY_CLASSES:
                        return hits
                    break  # one definition per base name
        return hits

    def _term_docs(self, name: str):  # noqa: ANN202
        """Chunks whose token set contains the symbol (via BM25 postings), tf-descending."""
        from patchproof.retrieval.lexical import tokenize

        toks = tokenize(name)
        if not toks:
            return []
        post = self.bm25.postings.get(toks[0], [])
        return sorted(post, key=lambda p: (-p[1], self.chunks[p[0]].chunk_id))

    def expand(self, text: str) -> SymbolExpansion:
        exp = SymbolExpansion(symbols=extract_issue_symbols(text))
        seen: set[str] = set()
        tests: list[SymbolHit] = []
        callers: list[SymbolHit] = []
        docs: list[SymbolHit] = []

        def push(h: SymbolHit) -> None:
            if h.chunk.chunk_id not in seen:
                seen.add(h.chunk.chunk_id)
                exp.hits.append(h)

        for sym in exp.symbols:
            if len(exp.resolved) >= MAX_SYMBOLS:
                break
            if sym.kind == "file":
                base = sym.name.split("/")[-1]
                matched = [
                    c
                    for c in self.chunks
                    if c.path.endswith(sym.name) or c.path.split("/")[-1] == base
                ][:2]
                for c in matched:
                    push(SymbolHit(c, "file", sym.name, PRIOR["file"]))
                if matched:
                    exp.resolved.append(sym.name)
                continue
            defs = self.definitions(sym.name)
            if not defs:
                continue
            exp.resolved.append(sym.name)
            for d in defs:
                push(SymbolHit(self._materialise(d), "definition", sym.name, PRIOR["definition"]))
                if d.chunk_type in ("class", "class_header"):
                    for h in self.hierarchy(d, sym.name):
                        push(h)
            def_paths = {d.path for d in defs}
            n_t = n_c = n_d = 0
            for i, _tf in self._term_docs(sym.name):
                c = self.chunks[i]
                if sym.name not in c.content:
                    continue
                if c.chunk_type == "doc" and n_d < 1 and len(docs) < MAX_DOCS:
                    docs.append(SymbolHit(c, "doc", sym.name, PRIOR["doc"]))
                    n_d += 1
                elif _is_test(c) and n_t < 2 and len(tests) < MAX_TESTS:
                    near = any(
                        c.path.split("/tests/")[0] == p.rsplit("/", 1)[0]
                        or c.path.startswith(p.rsplit("/", 1)[0])
                        for p in def_paths
                    )
                    if near or n_t == 0:
                        tests.append(SymbolHit(c, "test", sym.name, PRIOR["test"]))
                        n_t += 1
                elif (
                    c.chunk_type in ("function", "method")
                    and not _is_test(c)
                    and f"{sym.name}(" in c.content
                    and n_c < 2
                    and len(callers) < MAX_CALLERS
                ):
                    callers.append(SymbolHit(c, "caller", sym.name, PRIOR["caller"]))
                    n_c += 1
        for h in [*tests, *callers, *docs]:
            push(h)
        return exp


def _is_test(c: Chunk) -> bool:
    p = Path(c.path)
    return c.chunk_type == "test" or "tests" in p.parts or p.name.startswith("test_")
