"""AST-aware, deterministic mutation operators. Replacements are spliced at exact source offsets so only
the mutated node changes (no whole-file reformatting). Nothing here executes the source."""

from __future__ import annotations

import ast
from dataclasses import dataclass

OPERATORS = (
    "compare_invert",
    "boundary",
    "bool_literal",
    "numeric_constant",
    "return_replace",
    "guard_removal",
    "bool_invert",
)

_INVERT = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
           ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt}  # fmt: skip
_BOUNDARY = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt}
_SIMPLE_GUARD_BODY = (ast.Return, ast.Raise, ast.Continue, ast.Break, ast.Pass)


@dataclass(frozen=True)
class Site:
    operator: str
    lineno: int
    col: int
    end_lineno: int
    end_col: int
    replacement: str
    description: str


def _pos(n: ast.AST) -> tuple[int, int, int, int]:
    return n.lineno, n.col_offset, n.end_lineno or n.lineno, n.end_col_offset or n.col_offset  # type: ignore[attr-defined]


def _site(op: str, node: ast.AST, replacement: str, desc: str) -> Site:
    a, b, c, d = _pos(node)
    return Site(op, a, b, c, d, replacement, desc)


def find_sites(source: str, *, region: tuple[int, int] | None = None) -> list[Site]:
    """All mutation sites inside `region` (inclusive line range) or the whole file."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    sites: list[Site] = []

    def in_region(node: ast.AST) -> bool:
        return region is None or (region[0] <= node.lineno <= region[1])  # type: ignore[attr-defined]

    for node in ast.walk(tree):
        if not hasattr(node, "lineno") or not in_region(node):
            continue
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            op = type(node.ops[0])
            if op in _INVERT:
                new = ast.Compare(left=node.left, ops=[_INVERT[op]()], comparators=node.comparators)
                sites.append(
                    _site(
                        "compare_invert",
                        node,
                        ast.unparse(new),
                        f"{op.__name__} -> {_INVERT[op].__name__}",
                    )
                )
            if op in _BOUNDARY:
                new = ast.Compare(
                    left=node.left, ops=[_BOUNDARY[op]()], comparators=node.comparators
                )
                sites.append(
                    _site(
                        "boundary",
                        node,
                        ast.unparse(new),
                        f"{op.__name__} -> {_BOUNDARY[op].__name__}",
                    )
                )
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                sites.append(
                    _site(
                        "bool_literal",
                        node,
                        str(not node.value),
                        f"{node.value} -> {not node.value}",
                    )
                )
            elif isinstance(node.value, int | float) and abs(node.value) < 10**9:
                new = node.value + 1
                sites.append(
                    _site("numeric_constant", node, repr(new), f"{node.value!r} -> {new!r}")
                )
        elif isinstance(node, ast.Return) and node.value is not None:
            if not (isinstance(node.value, ast.Constant) and node.value.value is None):
                sites.append(_site("return_replace", node, "return None", "return value -> None"))
        elif isinstance(node, ast.If):
            test = node.test
            sites.append(
                _site("bool_invert", test, f"not ({ast.unparse(test)})", "condition negated")
            )
            if (
                not node.orelse
                and len(node.body) == 1
                and isinstance(node.body[0], _SIMPLE_GUARD_BODY)
            ):
                sites.append(_site("guard_removal", node, "pass", "simple guard removed"))
    return sites


def apply_site(source: str, site: Site) -> str:
    """Splice `site.replacement` over the exact node span. Offsets from `ast` are UTF-8 byte columns."""
    lines = source.splitlines(keepends=True)

    def char_col(lineno: int, byte_col: int) -> int:
        return len(lines[lineno - 1].encode("utf-8")[:byte_col].decode("utf-8", "ignore"))

    start = sum(len(x) for x in lines[: site.lineno - 1]) + char_col(site.lineno, site.col)
    end = sum(len(x) for x in lines[: site.end_lineno - 1]) + char_col(
        site.end_lineno, site.end_col
    )
    return source[:start] + site.replacement + source[end:]


def enclosing_function_regions(source: str, changed_lines: set[int]) -> list[tuple[int, int]]:
    """Line ranges of the INNERMOST functions containing any changed line (the permitted mutation region)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    regions: list[tuple[int, int]] = []
    for ln in sorted(changed_lines):
        inner = [f for f in funcs if f.lineno <= ln <= (f.end_lineno or f.lineno)]
        if inner:
            f = min(inner, key=lambda f: (f.end_lineno or f.lineno) - f.lineno)
            span = (f.lineno, f.end_lineno or f.lineno)
            if span not in regions:
                regions.append(span)
    return regions
