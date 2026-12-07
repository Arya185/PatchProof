"""ecv-spec-2: closed, discriminated expression tree + trusted deterministic evaluator. No eval/exec/getattr dispatch/imports/IO.

Expected-value expressions never contain `result` (no call of the function under test); `member` is allowed only on the repository
result and only for names in MEMBER_REGISTRY. All limits are enforced before and during evaluation.
"""

from __future__ import annotations

import math
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

SPEC_VERSION = "ecv-spec-2"
MAX_DEPTH, MAX_NODES, MAX_COLLECTION, MAX_STRING, MAX_INT, MAX_STEPS = 8, 64, 128, 512, 10**12, 2000
MEMBER_REGISTRY = frozenset({"name"})  # explicitly registered readable members of a repository RESULT
ARITH, AGG, CMP = ("add", "sub", "mul", "div"), ("sum", "mean", "min", "max"), ("eq", "ne", "lt", "le", "gt", "ge")
PRED = ("nonempty", "all_numeric", "even_length", "odd_length", "sorted")


class _N(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Int(_N):
    op: Literal["int"]
    value: int


class Float(_N):
    op: Literal["float"]
    value: float


class Bool(_N):
    op: Literal["bool"]
    value: bool


class Str(_N):
    op: Literal["str"]
    value: str = Field(max_length=MAX_STRING)


class Null(_N):
    op: Literal["null"]


class ListN(_N):
    op: Literal["list", "tuple"]
    items: list[Expr] = Field(max_length=MAX_COLLECTION)


class Arg(_N):
    op: Literal["arg"]
    index: int = Field(ge=0, le=7)


class Result(_N):
    op: Literal["result"]


class BinN(_N):
    op: Literal["add", "sub", "mul", "div"]
    left: Expr
    right: Expr


class LenN(_N):
    op: Literal["len"]
    arg: Expr


class IndexN(_N):
    op: Literal["index"]
    seq: Expr
    idx: Expr


class AggN(_N):
    op: Literal["sum", "mean", "min", "max"]
    arg: Expr


class CmpN(_N):
    op: Literal["eq", "ne", "lt", "le", "gt", "ge"]
    left: Expr
    right: Expr


class BoolN(_N):
    op: Literal["and", "or", "not"]
    args: list[Expr] = Field(min_length=1, max_length=8)


class PredN(_N):
    op: Literal["nonempty", "all_numeric", "even_length", "odd_length", "sorted"]
    arg: Expr


class MemberN(_N):
    op: Literal["member"]
    obj: Expr
    name: str = Field(max_length=40)


class ApproxN(_N):
    op: Literal["approx"]
    left: Expr
    right: Expr
    rel_tol: float = Field(default=1e-9, gt=0, le=1e-3)
    abs_tol: float = Field(default=0.0, ge=0, le=1e-3)


Expr = Annotated[Union[Int, Float, Bool, Str, Null, ListN, Arg, Result, BinN, LenN, IndexN, AggN, CmpN, BoolN, PredN, MemberN, ApproxN], Field(discriminator="op")]  # noqa: UP007
for _c in (ListN, BinN, LenN, IndexN, AggN, CmpN, BoolN, PredN, MemberN, ApproxN):
    _c.model_rebuild()


class ExprError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def children(n: object) -> list[object]:
    out: list[object] = []
    for f in ("items", "args"):
        if hasattr(n, f):
            out += list(getattr(n, f))
    for f in ("left", "right", "arg", "seq", "idx", "obj"):
        if hasattr(n, f):
            out.append(getattr(n, f))
    return out


def validate_tree(n: object, *, allow_result: bool, depth: int = 1, counter: list[int] | None = None) -> None:
    """Static validation before any evaluation."""
    counter = counter if counter is not None else [0]
    counter[0] += 1
    if depth > MAX_DEPTH or counter[0] > MAX_NODES:
        raise ExprError("EXPRESSION_LIMIT_EXCEEDED", f"depth<={MAX_DEPTH}, nodes<={MAX_NODES}")
    op = getattr(n, "op", None)
    if op == "result" and not allow_result:
        raise ExprError("CIRCULAR_ORACLE", "expected-value and precondition expressions cannot reference the function result")
    if op == "member":
        if getattr(n, "name", "") not in MEMBER_REGISTRY:
            raise ExprError("UNSUPPORTED_OPERATOR", f"member {getattr(n, 'name', '')!r} is not registered")
        if getattr(getattr(n, "obj", None), "op", None) != "result":
            raise ExprError("UNSUPPORTED_OPERATOR", "member access is allowed on the repository result only")
    for c in children(n):
        validate_tree(c, allow_result=allow_result, depth=depth + 1, counter=counter)


def is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _finite(v: float) -> float:
    if isinstance(v, float) and not math.isfinite(v):
        raise ExprError("NONFINITE_NUMBER")
    if isinstance(v, int) and abs(v) > MAX_INT:
        raise ExprError("EXPRESSION_LIMIT_EXCEEDED", "integer magnitude")
    return v


def evaluate(n: object, args: list[object], result: object = None, *, _steps: list[int] | None = None) -> object:
    steps = _steps if _steps is not None else [0]
    steps[0] += 1
    if steps[0] > MAX_STEPS:
        raise ExprError("EXPRESSION_LIMIT_EXCEEDED", "steps")
    op = n.op  # type: ignore[attr-defined]
    ev = lambda x: evaluate(x, args, result, _steps=steps)  # noqa: E731

    def seq(x: object) -> list | tuple:
        v = ev(x)
        if not isinstance(v, (list, tuple)) or len(v) > MAX_COLLECTION:
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "a bounded list or tuple is required")
        return v

    def num(x: object) -> float | int:
        v = ev(x)
        if not is_num(v):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "a number is required (booleans are not numbers)")
        return v  # type: ignore[return-value]

    if op in ("int", "float", "bool", "str"):
        v = n.value  # type: ignore[attr-defined]
        return _finite(v) if op in ("int", "float") else v
    if op == "null":
        return None
    if op in ("list", "tuple"):
        items = [ev(i) for i in n.items]  # type: ignore[attr-defined]
        return items if op == "list" else tuple(items)
    if op == "arg":
        i = n.index  # type: ignore[attr-defined]
        if i >= len(args):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "argument index out of range")
        return args[i]
    if op == "result":
        return result
    if op in ARITH:
        a, b = num(n.left), num(n.right)  # type: ignore[attr-defined]
        if op == "div":
            if b == 0:
                raise ExprError("DIVISION_BY_ZERO")
            return _finite(a / b)
        return _finite({"add": a + b, "sub": a - b, "mul": a * b}[op])
    if op == "len":
        v = ev(n.arg)  # type: ignore[attr-defined]
        if not isinstance(v, (list, tuple, str)):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "len needs a list, tuple or string")
        return len(v)
    if op == "index":
        s, i = seq(n.seq), ev(n.idx)  # type: ignore[attr-defined]
        if not isinstance(i, int) or isinstance(i, bool) or not (-len(s) <= i < len(s)):
            raise ExprError("INVALID_INDEX")
        return s[i]
    if op in AGG:
        s = seq(n.arg)  # type: ignore[attr-defined]
        if not s:
            raise ExprError("EMPTY_AGGREGATION")
        if not all(is_num(x) for x in s):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "numeric elements required")
        return _finite({"sum": lambda: sum(s), "mean": lambda: sum(s) / len(s), "min": lambda: min(s), "max": lambda: max(s)}[op]())
    if op in CMP:
        a, b = ev(n.left), ev(n.right)  # type: ignore[attr-defined]
        if op in ("eq", "ne"):
            if is_num(a) != is_num(b) or (isinstance(a, bool) != isinstance(b, bool)):
                return op == "ne"
            return (a == b) if op == "eq" else (a != b)
        if not (is_num(a) and is_num(b)) and not (isinstance(a, str) and isinstance(b, str)):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "ordering needs two numbers or two strings")
        return {"lt": a < b, "le": a <= b, "gt": a > b, "ge": a >= b}[op]  # type: ignore[operator]
    if op in ("and", "or", "not"):
        vals = [ev(x) for x in n.args]  # type: ignore[attr-defined]
        if not all(isinstance(v, bool) for v in vals):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "boolean operands required")
        if op == "not":
            return not vals[0]
        return all(vals) if op == "and" else any(vals)
    if op in PRED:
        s = seq(n.arg)  # type: ignore[attr-defined]
        if op == "nonempty":
            return len(s) > 0
        if op == "all_numeric":
            return all(is_num(x) for x in s)
        if op == "even_length":
            return len(s) % 2 == 0
        if op == "odd_length":
            return len(s) % 2 == 1
        if not all(is_num(x) for x in s):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "sorted needs numeric elements")
        return all(s[i] <= s[i + 1] for i in range(len(s) - 1))
    if op == "member":
        if n.name not in MEMBER_REGISTRY:  # type: ignore[attr-defined]
            raise ExprError("UNSUPPORTED_OPERATOR", "member")
        v = ev(n.obj)  # type: ignore[attr-defined]
        if v is None or isinstance(v, (int, float, str, bool, list, tuple, dict)):
            raise ExprError("EXPRESSION_TYPE_MISMATCH", "result has no registered member (it is a plain scalar or collection)")
        return v.__dict__[n.name] if n.name in getattr(v, "__dict__", {}) else _slot(v, n.name)  # type: ignore[attr-defined]
    if op == "approx":
        a, b = num(n.left), num(n.right)  # type: ignore[attr-defined]
        return abs(a - b) <= max(n.abs_tol, n.rel_tol * max(abs(a), abs(b)))  # type: ignore[attr-defined]
    raise ExprError("UNSUPPORTED_OPERATOR", str(op))


def _slot(obj: object, name: str) -> object:
    """Read a REGISTERED member through its class descriptor only (no arbitrary getattr on model-chosen names: the name is registry-checked)."""
    for klass in type(obj).__mro__:
        if name in klass.__dict__:
            d = klass.__dict__[name]
            if hasattr(d, "__get__"):
                return d.__get__(obj, type(obj))
            return d
    raise ExprError("EXPRESSION_TYPE_MISMATCH", "registered member not present on the result")
