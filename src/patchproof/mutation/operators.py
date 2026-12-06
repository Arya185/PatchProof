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

OPERATORS_V11 = (
    *OPERATORS,
    "class_attr_omission",
    "assignment_omission",
    "collection_element_omission",
    "empty_collection",
    "string_literal",
)
OPERATOR_VERSIONS = {
    "v1.0": {op: "1.0" for op in OPERATORS},
    "v1.1": {
        **{op: "1.0" for op in OPERATORS},
        **{op: "1.1" for op in OPERATORS_V11[len(OPERATORS) :]},
    },
}
_LITERAL_NODES = (
    ast.Constant,
    ast.Tuple,
    ast.List,
    ast.Set,
    ast.Dict,
    ast.Name,
    ast.Attribute,
    ast.UnaryOp,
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


def _parents(tree: ast.AST) -> dict[int, ast.AST]:
    return {id(c): p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}


def _declarative_sites(tree: ast.AST, in_region) -> list[Site]:  # noqa: ANN001
    """Generic declarative operators (v1.1): attribute/assignment omission, literal-collection and string edits."""
    out: list[Site] = []
    parent = _parents(tree)
    class_body_stmts = {
        id(s) for n in ast.walk(tree) if isinstance(n, ast.ClassDef) for s in n.body
    }
    for node in ast.walk(tree):
        if not hasattr(node, "lineno") or not in_region(node):
            continue
        if isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            simple = (
                len(targets) == 1
                and isinstance(targets[0], ast.Name)
                and getattr(node, "value", None) is not None
            )
            if simple:
                has_call = any(isinstance(x, ast.Call) for x in ast.walk(node.value))  # type: ignore[union-attr]
                if (
                    id(node) in class_body_stmts
                    and not has_call
                    and isinstance(node.value, _LITERAL_NODES)
                ):  # type: ignore[union-attr]
                    out.append(
                        _site(
                            "class_attr_omission",
                            node,
                            "pass",
                            f"class attribute {targets[0].id!r} omitted",
                        )
                    )  # type: ignore[union-attr]
                elif id(node) not in class_body_stmts and not has_call:
                    out.append(
                        _site(
                            "assignment_omission",
                            node,
                            "pass",
                            f"assignment to {targets[0].id!r} omitted",
                        )
                    )  # type: ignore[union-attr]
        elif isinstance(node, ast.Tuple | ast.List | ast.Set):
            par = parent.get(id(node))
            if (
                isinstance(getattr(node, "ctx", None), ast.Store)
                or isinstance(par, ast.Subscript)
                or any(isinstance(e, ast.Starred) for e in node.elts)
            ):
                continue
            kind = type(node)
            if node.elts:
                idxs = sorted({0, len(node.elts) - 1})
                for i in idxs:
                    rest = [e for j, e in enumerate(node.elts) if j != i]
                    new = (
                        ast.unparse(
                            kind(elts=rest, ctx=ast.Load())
                            if kind is not ast.Set
                            else ast.Set(elts=rest)
                        )
                        if rest or kind is not ast.Set
                        else "set()"
                    )
                    out.append(
                        _site("collection_element_omission", node, new, f"element {i} omitted")
                    )
                empty = "set()" if kind is ast.Set else "()" if kind is ast.Tuple else "[]"
                out.append(
                    _site(
                        "empty_collection", node, empty, f"{kind.__name__.lower()} literal emptied"
                    )
                )
        elif isinstance(node, ast.Dict) and node.keys:
            out.append(_site("empty_collection", node, "{}", "dict literal emptied"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            par = parent.get(id(node))
            if isinstance(
                par, ast.Expr | ast.JoinedStr | ast.FormattedValue
            ):  # docstrings / f-string parts
                continue
            out.append(
                _site(
                    "string_literal",
                    node,
                    '""' if node.value else '"x"',
                    "string literal substituted",
                )
            )
    return out


def find_sites(
    source: str, *, region: tuple[int, int] | None = None, operator_set: str = "v1.0"
) -> list[Site]:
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
    if operator_set == "v1.1":
        sites += _declarative_sites(tree, in_region)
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


def changed_statement_regions(source: str, changed_lines: set[int]) -> list[tuple[int, int]]:
    """Line spans of the innermost SIMPLE statements (not inside any function) that contain changed lines:
    the permitted region for declarative candidate changes such as class attributes or module constants."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    simple = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign | ast.AnnAssign | ast.AugAssign | ast.Expr)
    ]
    regions: list[tuple[int, int]] = []
    for ln in sorted(changed_lines):
        if any(f.lineno <= ln <= (f.end_lineno or f.lineno) for f in funcs):
            continue  # handled by the function regions
        inner = [s for s in simple if s.lineno <= ln <= (s.end_lineno or s.lineno)]
        if inner:
            s = min(inner, key=lambda s: (s.end_lineno or s.lineno) - s.lineno)
            span = (s.lineno, s.end_lineno or s.lineno)
            if span not in regions:
                regions.append(span)
    return regions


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
