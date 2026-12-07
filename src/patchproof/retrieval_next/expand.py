"""Bounded depth-1 static structural expansion. Uses only the indexed chunks and Python `ast`; unresolved/dynamic references are reported, never turned into edges.
Priors and ordering are HEURISTIC constants (not trained, not tuned on any benchmark outcome)."""

from __future__ import annotations

import ast
import re
import textwrap
from dataclasses import dataclass, field
from typing import Any

EXPANSION_VERSION = "structural-expansion-0.5"
KIND_ORDER = ("test", "caller", "import", "doc")  # heuristic preference within a seed
PRIOR = {"test": 0.8, "caller": 0.7, "import": 0.4, "doc": 0.75}  # heuristic
DOC_SUFFIX = (".md", ".rst", ".txt")
DYNAMIC = {"getattr", "__import__", "import_module", "eval", "exec"}


@dataclass(frozen=True)
class Limits:
    max_depth: int = 1
    max_additional: int = 24
    per_seed: int = 4

    def __post_init__(self) -> None:
        if self.max_depth != 1:
            raise ValueError("only depth 1 is supported; deeper expansion would require call-graph resolution")


@dataclass
class Expansion:
    edges: list[tuple[Any, str, str]] = field(default_factory=list)  # (chunk, kind, seed symbol)
    unresolved: list[dict[str, str]] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)


def _is_test(path: str) -> bool:
    p = path.lower()
    return "/tests/" in p or p.startswith("tests/") or "/test_" in p or p.rsplit("/", 1)[-1].startswith("test_")


def _classify(c: Any, leaf: str, mod: str) -> tuple[str | None, str | None]:  # noqa: ANN401
    """-> (kind, unresolved_reason). Never infers an edge from text similarity alone for code."""
    if c.path.endswith(DOC_SUFFIX) or c.chunk_type == "doc":
        return ("doc", None) if re.search(rf"\b{re.escape(leaf)}\b", c.content) else (None, None)
    if not c.path.endswith(".py"):
        return None, None
    try:
        tree = ast.parse(textwrap.dedent(c.content))
    except SyntaxError:
        return None, "unparseable_chunk" if re.search(rf"\b{re.escape(leaf)}\b", c.content) else None
    kind: str | None = None
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            if (isinstance(f, ast.Name) and f.id == leaf) or (isinstance(f, ast.Attribute) and f.attr == leaf):
                kind = "test" if _is_test(c.path) else "caller"
            elif isinstance(f, ast.Name | ast.Attribute) and (getattr(f, "id", None) or getattr(f, "attr", None)) in DYNAMIC:
                if any(isinstance(a, ast.Constant) and a.value == leaf for a in n.args):
                    return None, "dynamic_reference"  # e.g. getattr(mod, "median"): uncertain, not an edge
        elif isinstance(n, ast.ImportFrom) and any(a.name == leaf for a in n.names) and (n.module or "").endswith(mod.rsplit(".", 1)[-1]):
            kind = kind or "import"
    return kind, None


def expand(chunks: list[Any], seeds: list[Any], limits: Limits | None = None) -> Expansion:  # noqa: ANN401
    lim = limits or Limits()
    out, seen = Expansion(), {s.chunk_id for s in seeds}
    scanned = 0
    for seed in seeds:
        leaf = (seed.symbol or "").split(".")[-1]
        if not leaf or len(out.edges) >= lim.max_additional:
            continue
        mod = seed.path[:-3].replace("/", ".") if seed.path.endswith(".py") else seed.path
        found: list[tuple[int, str, int, Any, str]] = []
        for c in chunks:
            if c.chunk_id in seen:
                continue
            scanned += 1
            kind, unres = _classify(c, leaf, mod)
            if unres:
                out.unresolved.append({"seed": seed.symbol, "path": c.path, "lines": f"{c.start_line}-{c.end_line}", "reason": unres})
            elif kind:
                found.append((KIND_ORDER.index(kind), c.path, c.start_line, c, kind))
        for _, _, _, c, kind in sorted(found, key=lambda x: x[:3])[: lim.per_seed]:
            if len(out.edges) >= lim.max_additional:
                break
            seen.add(c.chunk_id)
            out.edges.append((c, kind, seed.symbol))
    out.stats = {"seeds": len(seeds), "chunks_scanned": scanned, "added": len(out.edges), "unresolved": len(out.unresolved), "max_additional": lim.max_additional, "per_seed": lim.per_seed, "max_depth": lim.max_depth}
    return out
