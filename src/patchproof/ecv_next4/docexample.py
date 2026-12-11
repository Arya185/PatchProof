"""Strict static parser for documentation examples (rule `doc_example`).

It recognises exactly one shape: a doctest call line `>>> symbol(<literal>, ...)` followed by exactly ONE output line holding a literal.
Everything is decided by `ast` node-type allowlists on text that is parsed with `ast.parse(..., mode="eval")` and then WALKED, never evaluated:
no eval/exec/compile of documentation text, no imports, no attribute traversal, no dynamic callable resolution, no comprehensions, lambdas or
executable argument expressions. Documentation text is never executed as Python source. The comparison later is VALUE equality of supported
literals (strict recursive type equality), not a repr comparison. Anything unsupported, unstable or ambiguous is a typed rejection (fail closed)."""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass
from typing import Any

PARSER_VERSION = "doc-example-parser-1"
MAX_SOURCE_CHARS, MAX_OUTPUT_CHARS, MAX_ARGS = 256, 200, 4
MAX_LIST_ITEMS, MAX_DEPTH, MAX_STR, MAX_INT = 8, 2, 128, 10**12
STAGES = ("structure", "expression", "call", "arguments", "output")
DENY = frozenset({"random", "rand", "randint", "randrange", "choice", "shuffle", "sample", "time", "now", "today", "uuid", "uuid1", "uuid4", "id", "hash", "input", "open", "print", "eval", "exec", "compile",
                  "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir", "exit", "quit", "help", "breakpoint", "sleep", "system", "popen"})
_EXC = re.compile(r"^\s*(Traceback|[A-Za-z_][A-Za-z0-9_]*(Error|Exception|Warning)\b)")
_UNSTABLE = re.compile(r"0x[0-9a-fA-F]{4,}|\bat 0x|<[^<>]*>|\bobject at\b")
_PREFIX = "DOC_EXAMPLE_"


@dataclass(frozen=True)
class DocExample:
    symbol: str
    args: list[Any]
    expected: Any
    prompt: str
    output: str


@dataclass(frozen=True)
class Reject:
    stage: str
    code: str  # always starts with DOC_EXAMPLE_
    detail: str = ""


class _Unsupported(Exception):
    def __init__(self, what: str) -> None:
        super().__init__(what)
        self.what = what


def _lit(node: ast.AST, depth: int = 0) -> Any:
    """Walk an AST node and return its value only if it is an allowlisted literal; never evaluate anything."""
    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool) or v is None:
            return v
        if isinstance(v, int):
            if abs(v) > MAX_INT:
                raise _Unsupported("OVERSIZED_INTEGER")
            return v
        if isinstance(v, float):
            if not math.isfinite(v):
                raise _Unsupported("NONFINITE_FLOAT")
            return v
        if isinstance(v, str):
            if len(v) > MAX_STR:
                raise _Unsupported("OVERSIZED_STRING")
            return v
        raise _Unsupported("CONSTANT_" + type(v).__name__.upper())
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
        v = node.operand.value
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            r = _lit(node.operand)
            return -r if isinstance(node.op, ast.USub) else r
        raise _Unsupported("UNARY_OPERAND")
    if isinstance(node, ast.List):
        if depth + 1 > MAX_DEPTH:
            raise _Unsupported("NESTING_TOO_DEEP")
        if len(node.elts) > MAX_LIST_ITEMS:
            raise _Unsupported("LIST_TOO_LONG")
        return [_lit(e, depth + 1) for e in node.elts]
    raise _Unsupported(type(node).__name__.upper())


def analyze(span: str) -> DocExample | Reject:  # noqa: PLR0911, PLR0912
    """Static analysis of an evidence span. The first failing stage decides the typed rejection."""
    text = span.replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if not lines or not lines[0].startswith(">>>"):
        return Reject("structure", _PREFIX + "NOT_A_DOCTEST_PROMPT")
    if len(lines) == 1:
        return Reject("structure", _PREFIX + "NO_EXPLICIT_OUTPUT")
    if any(ln.startswith(">>>") for ln in lines[1:]):
        return Reject("structure", _PREFIX + "MULTIPLE_PROMPTS")
    if lines[1].startswith("..."):
        return Reject("structure", _PREFIX + "CONTINUATION_OR_ELLIPSIS")
    if len(lines) > 2:
        return Reject("structure", _PREFIX + "MULTILINE_OR_EXTRA_TEXT")
    prompt, output = lines
    if not prompt.startswith(">>> "):
        return Reject("structure", _PREFIX + "NOT_A_DOCTEST_PROMPT")
    src = prompt[4:].strip()
    if "#" in src:
        return Reject("structure", _PREFIX + "COMMENT_OR_DIRECTIVE")
    if len(src) > MAX_SOURCE_CHARS or len(output) > MAX_OUTPUT_CHARS:
        return Reject("structure", _PREFIX + "OVERSIZED")
    try:
        tree = ast.parse(src, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return Reject("expression", _PREFIX + "NOT_A_SINGLE_EXPRESSION")
    call = tree.body
    if not isinstance(call, ast.Call):
        return Reject("call", _PREFIX + "NOT_A_CALL", type(call).__name__)
    if not isinstance(call.func, ast.Name):
        return Reject("call", _PREFIX + "ATTRIBUTE_OR_DYNAMIC_CALLABLE", type(call.func).__name__)
    name = call.func.id
    if name.startswith("_") or name in DENY:
        return Reject("call", _PREFIX + "UNSUPPORTED_CALLABLE")
    if call.keywords:
        return Reject("call", _PREFIX + "KEYWORD_ARGUMENTS_UNSUPPORTED")
    if any(isinstance(a, ast.Starred) for a in call.args):
        return Reject("call", _PREFIX + "STARRED_ARGUMENT_UNSUPPORTED")
    if len(call.args) > MAX_ARGS:
        return Reject("call", _PREFIX + "TOO_MANY_ARGUMENTS")
    try:
        args = [_lit(a) for a in call.args]
    except _Unsupported as e:
        return Reject("arguments", _PREFIX + "UNSUPPORTED_ARGUMENT", e.what)
    if "..." in output:
        return Reject("output", _PREFIX + "ELLIPSIS_OUTPUT")
    if _EXC.match(output):
        return Reject("output", _PREFIX + "EXCEPTION_OUTPUT_UNSUPPORTED")
    if _UNSTABLE.search(output):
        return Reject("output", _PREFIX + "UNSTABLE_REPRESENTATION")
    try:
        otree = ast.parse(output, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return Reject("output", _PREFIX + "UNSUPPORTED_OUTPUT_REPRESENTATION")
    try:
        expected = _lit(otree.body)
    except _Unsupported as e:
        return Reject("output", _PREFIX + "UNSUPPORTED_OUTPUT_TYPE", e.what)
    if expected is None:
        return Reject("output", _PREFIX + "OUTPUT_NONE_AMBIGUOUS")
    return DocExample(name, args, expected, prompt, output)


def strict_equal(a: Any, b: Any) -> bool:
    """Recursive equality with exact types: bool is not int, int is not float, list is not tuple."""
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b))  # noqa: B905  (lengths checked; zip strict= needs py3.10)
    if isinstance(a, float):
        return math.isfinite(a) and math.isfinite(b) and a == b
    return bool(a == b)


def lit_node(v: Any) -> dict[str, Any]:
    if isinstance(v, bool):
        return {"op": "bool", "value": v}
    if isinstance(v, int):
        return {"op": "int", "value": v}
    if isinstance(v, float):
        return {"op": "float", "value": v}
    if isinstance(v, str):
        return {"op": "str", "value": v}
    if isinstance(v, list):
        return {"op": "list", "items": [lit_node(x) for x in v]}
    raise ValueError("unsupported literal")
